package generators

import (
	"encoding/json"
	"os"
	"reflect"
	"sort"
	"strings"
	"testing"

	"github.com/tomiya7688/tomiya_code_atlas/internal/commonir"
)

const classDiagramPartitionFixturePath = "../../../tests/fixtures/analyzers/partition_v1.json"

//	{
//	  責務: [TestClassDiagramPartitionsMatchSharedFixture: 共通partitionの小規模・再帰・cycle・共有hub fixtureがクラス図にも反映されることを検証する,]
//	  前提: [partition_v1.jsonはPythonとGoのpartition挙動を共有する期待値である,]
//	  期待: [クラス図の所属classが期待series/sharedと一致し、生成bundleが決定的である,]
//	}
func TestClassDiagramPartitionsMatchSharedFixture(t *testing.T) {
	type expectedPartition struct {
		Series [][]string `json:"series"`
		Shared []string   `json:"shared"`
	}
	type partitionCase struct {
		Name           string            `json:"name"`
		Nodes          []string          `json:"nodes"`
		Edges          [][]string        `json:"edges"`
		FanInThreshold int               `json:"fan_in_threshold"`
		Expected       expectedPartition `json:"expected"`
	}
	var fixture struct {
		Cases []partitionCase `json:"cases"`
	}

	data, err := os.ReadFile(classDiagramPartitionFixturePath)
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(data, &fixture); err != nil {
		t.Fatal(err)
	}

	for _, tc := range fixture.Cases {
		t.Run(tc.Name, func(t *testing.T) {
			for _, edge := range tc.Edges {
				if len(edge) != 2 {
					t.Fatalf("fixture edge must contain caller and callee, got %#v", edge)
				}
			}
			module := classDiagramModule(tc.Nodes, tc.Edges)
			bundle, err := BuildClassDiagramBundle(module, tc.FanInThreshold, nil)
			if err != nil {
				t.Fatal(err)
			}

			regular, shared := ownedClassGroups(bundle)
			if !reflect.DeepEqual(regular, tc.Expected.Series) {
				t.Errorf("regular class groups = %#v, want %#v", regular, tc.Expected.Series)
			}
			if !reflect.DeepEqual(shared, tc.Expected.Shared) {
				t.Errorf("shared classes = %#v, want %#v", shared, tc.Expected.Shared)
			}
			if len(bundle.Diagrams) != len(tc.Expected.Series)+len(tc.Expected.Shared) {
				t.Fatalf("diagram count = %d, want %d", len(bundle.Diagrams), len(tc.Expected.Series)+len(tc.Expected.Shared))
			}
			assertClassRelationsRetained(t, bundle, tc.Edges)
			assertCrossDiagramReferences(t, bundle, tc.Edges)

			for attempt := 0; attempt < 3; attempt++ {
				repeated, err := BuildClassDiagramBundle(module, tc.FanInThreshold, nil)
				if err != nil {
					t.Fatal(err)
				}
				if !reflect.DeepEqual(repeated, bundle) {
					t.Fatalf("class diagram bundle changed on repeat %d", attempt+1)
				}
			}
		})
	}
}

//	{
//	  責務: [classDiagramModule: 共通partition fixtureをclass宣言とcallerのmethod callへ変換する,]
//	  引数: [nodes: class名一覧, edges: callerからcalleeへのfixture relation,]
//	  戻り値: [commonir.Module: class diagram generatorが解析する言語非依存module,]
//	}
func classDiagramModule(nodes []string, edges [][]string) commonir.Module {
	classNames := make(map[string]struct{}, len(nodes)+len(edges)*2)
	for _, node := range nodes {
		classNames[node] = struct{}{}
	}
	calls := make(map[string][]string)
	for _, edge := range edges {
		classNames[edge[0]] = struct{}{}
		classNames[edge[1]] = struct{}{}
		calls[edge[0]] = append(calls[edge[0]], edge[1])
	}
	sortedClasses := make([]string, 0, len(classNames))
	for name := range classNames {
		sortedClasses = append(sortedClasses, name)
	}
	sort.Strings(sortedClasses)

	module := commonir.Module{Language: "go", Entities: make([]commonir.Entity, 0, len(sortedClasses)*2)}
	for _, node := range sortedClasses {
		module.Entities = append(module.Entities, commonir.Entity{Kind: "class", Name: node})
	}
	for _, caller := range sortedClasses {
		if len(calls[caller]) == 0 {
			continue
		}
		parent := caller
		module.Entities = append(module.Entities, commonir.Entity{
			Kind: "method", Name: "run", Parent: &parent, Calls: calls[caller],
		})
	}
	return module
}

//	{
//	  責務: [ownedClassGroups: bundle内で実体を所有するregular seriesとshared図のclassを並べる,]
//	  引数: [bundle: class diagram generatorの出力,]
//	  戻り値: [regular: 通常図ごとの所有class一覧, shared: shared図の所有class一覧,]
//	}
func ownedClassGroups(bundle ClassDiagramBundle) ([][]string, []string) {
	regular := make([][]string, 0)
	shared := make([]string, 0)
	for _, diagram := range bundle.Diagrams {
		owned := make([]string, 0)
		for _, node := range diagram.Nodes {
			if !node.External {
				owned = append(owned, node.Name)
			}
		}
		sort.Strings(owned)
		if strings.HasPrefix(diagram.Name, "shared_") {
			shared = append(shared, owned...)
		} else {
			regular = append(regular, owned)
		}
	}
	return regular, shared
}

//	{
//	  責務: [assertClassRelationsRetained: fixtureで指定したclass relationが出力図に残ることを検証する,]
//	  引数: [t: test report先, bundle: 検証するclass diagram bundle, edges: fixture relation,]
//	}
func assertClassRelationsRetained(t *testing.T, bundle ClassDiagramBundle, edges [][]string) {
	t.Helper()
	retained := make(map[[2]string]bool)
	for _, diagram := range bundle.Diagrams {
		for _, relation := range diagram.Relations {
			retained[[2]string{relation.Source, relation.Target}] = true
		}
	}
	for _, edge := range edges {
		if !retained[[2]string{edge[0], edge[1]}] {
			t.Errorf("class relation %q -> %q was not retained in any diagram", edge[0], edge[1])
		}
	}
}

//	{
//	  責務: [assertCrossDiagramReferences: 分割されたclass間のstubが所有diagramを参照することを検証する,]
//	  引数: [t: test report先, bundle: 検証するclass diagram bundle, edges: fixture relation,]
//	}
func assertCrossDiagramReferences(t *testing.T, bundle ClassDiagramBundle, edges [][]string) {
	t.Helper()
	owners := make(map[string]string)
	for _, diagram := range bundle.Diagrams {
		for _, node := range diagram.Nodes {
			if !node.External {
				owners[node.Name] = diagram.Name
			}
		}
	}
	for _, edge := range edges {
		sourceOutput, sourceExists := owners[edge[0]]
		targetOutput, targetExists := owners[edge[1]]
		if !sourceExists || !targetExists || sourceOutput == targetOutput {
			continue
		}
		stubExists := false
		for _, diagram := range bundle.Diagrams {
			if diagram.Name != sourceOutput {
				continue
			}
			for _, node := range diagram.Nodes {
				if node.Name == edge[1] && node.External && node.ReferenceOutput == targetOutput {
					stubExists = true
				}
			}
		}
		if !stubExists {
			t.Errorf("diagram %q lacks reference to class %q in %q", sourceOutput, edge[1], targetOutput)
		}
	}
}
