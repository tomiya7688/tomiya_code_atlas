package analyzers

import (
	"encoding/json"
	"os"
	"reflect"
	"testing"

	"github.com/tomiya7688/tomiya_code_atlas/internal/commonir"
)

const relationsFixturePath = "../../../tests/fixtures/analyzers/relations_v1.json"

func TestClassObjectAndComponentRelationsMatchSharedGolden(t *testing.T) {
	type componentModule struct {
		Name      string   `json:"name"`
		Component string   `json:"component"`
		Imports   []string `json:"imports"`
	}
	type expected struct {
		ClassNodes             []string                  `json:"class_nodes"`
		ClassEdges             []ClassRelationEdge       `json:"class_edges"`
		ObjectNodes            []string                  `json:"object_nodes"`
		ObjectEdges            []ObjectRelationEdge      `json:"object_edges"`
		ObjectCycles           [][]string                `json:"object_cycles"`
		ComponentNodes         []string                  `json:"component_nodes"`
		ComponentEdges         []ComponentDependencyEdge `json:"component_edges"`
		ComponentExternalNodes []string                  `json:"component_external_nodes"`
		ComponentCycles        [][]string                `json:"component_cycles"`
	}
	var fixture struct {
		CommonIR         commonir.Module   `json:"common_ir"`
		ComponentModules []componentModule `json:"component_modules"`
		Expected         expected          `json:"expected"`
	}
	data, err := os.ReadFile(relationsFixturePath)
	if err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(data, &fixture); err != nil {
		t.Fatal(err)
	}

	classGraph := BuildClassRelationGraph(fixture.CommonIR)
	if !reflect.DeepEqual(classGraph.Nodes(), fixture.Expected.ClassNodes) {
		t.Fatalf("class nodes = %#v", classGraph.Nodes())
	}
	if !reflect.DeepEqual(classGraph.Edges(), fixture.Expected.ClassEdges) {
		t.Fatalf("class edges = %#v", classGraph.Edges())
	}
	if got := classGraph.IncomingClassCount()["Helper"]; got != 2 {
		t.Fatalf("Helper incoming classes = %d, want 2", got)
	}
	if got := classGraph.IncomingCallCount()["Helper"]; got != 6 {
		t.Fatalf("Helper incoming calls = %d, want 6", got)
	}
	if got := classGraph.FanOut()["Service"]; got != 4 {
		t.Fatalf("Service structural fan-out = %d, want 4 unique class pairs", got)
	}

	objectGraph := BuildObjectRelationGraph(fixture.CommonIR)
	if !reflect.DeepEqual(objectGraph.Nodes(), fixture.Expected.ObjectNodes) {
		t.Fatalf("object nodes = %#v", objectGraph.Nodes())
	}
	if !reflect.DeepEqual(objectGraph.Edges(), fixture.Expected.ObjectEdges) {
		t.Fatalf("object edges = %#v", objectGraph.Edges())
	}
	if !reflect.DeepEqual(objectGraph.Cycles(), fixture.Expected.ObjectCycles) {
		t.Fatalf("object cycles = %#v", objectGraph.Cycles())
	}

	componentUnits := make([]ComponentDependencyUnit, 0, len(fixture.ComponentModules))
	for _, item := range fixture.ComponentModules {
		componentUnits = append(componentUnits, ComponentDependencyUnit{
			Module: ModuleDependencyUnit{
				Name:     item.Name,
				CommonIR: commonir.Module{Language: "python", Entities: []commonir.Entity{}, Imports: item.Imports, Diagnostics: []commonir.Diagnostic{}},
			},
			Component: item.Component,
		})
	}
	componentGraph := BuildComponentDependencyGraph(componentUnits)
	if !reflect.DeepEqual(componentGraph.Nodes(), fixture.Expected.ComponentNodes) {
		t.Fatalf("component nodes = %#v", componentGraph.Nodes())
	}
	if !reflect.DeepEqual(componentGraph.Edges(), fixture.Expected.ComponentEdges) {
		t.Fatalf("component edges = %#v", componentGraph.Edges())
	}
	if !reflect.DeepEqual(componentGraph.ExternalNodes(), fixture.Expected.ComponentExternalNodes) {
		t.Fatalf("external nodes = %#v", componentGraph.ExternalNodes())
	}
	if !reflect.DeepEqual(componentGraph.Cycles(), fixture.Expected.ComponentCycles) {
		t.Fatalf("component cycles = %#v", componentGraph.Cycles())
	}
}

func TestClassPairsDeduplicatesSemanticRelationsForStructuralGraphs(t *testing.T) {
	pairs := classPairs([]ClassRelationEdge{
		{Caller: "Service", Callee: "Helper", Relation: "type_reference"},
		{Caller: "Service", Callee: "Helper", Relation: "method_call"},
		{Caller: "Caller", Callee: "Helper", Relation: "instantiation"},
	})
	want := []relationPair{{caller: "Service", callee: "Helper"}, {caller: "Caller", callee: "Helper"}}
	if !reflect.DeepEqual(pairs, want) {
		t.Fatalf("classPairs() = %#v, want %#v", pairs, want)
	}
}

func TestNormalizeClassReferenceRemovesPointerAndQuoteWrappers(t *testing.T) {
	for input, want := range map[string]string{
		"*Helper":         "Helper",
		"* *pkg.Helper":   "pkg.Helper",
		" 'Helper' ":      "Helper",
		"*'*pkg.Helper'":  "pkg.Helper",
		"' *pkg.Helper '": "pkg.Helper",
	} {
		if got := normalizeClassReference(input); got != want {
			t.Errorf("normalizeClassReference(%q) = %q, want %q", input, got, want)
		}
	}
}

func TestClassRelationsUseResolvedCallsToDistinguishSameNamedGoMethod(t *testing.T) {
	dependency := "Dependency"
	service := "Service"
	graph := BuildClassRelationGraph(commonir.Module{Entities: []commonir.Entity{
		{Kind: "class", Name: dependency},
		{Kind: "method", Name: dependency, Parent: &dependency},
		{Kind: "class", Name: service},
		{
			Kind: "method", Name: "run", Parent: &service,
			Calls:        []string{"Dependency", "unresolved", "module.Dependency"},
			CallSequence: []string{"Dependency", "Dependency", "Dependency", "Dependency", "module.Dependency"},
			ResolvedCalls: []string{
				"func (*p.Dependency).Dependency()",
				"type p.Dependency struct{}",
				"func (*p.Dependency).Dependency()",
				"type p.Dependency struct{}",
			},
			ResolvedCallSequenceIndices: []int{0, 2, 3, 4},
		},
	}})
	counts := make(map[string]int)
	for _, edge := range graph.Edges() {
		if edge.Caller == service && edge.Callee == dependency {
			counts[edge.Relation] = edge.Count
		}
	}
	if counts["method_call"] != 3 || counts["instantiation"] != 2 {
		t.Fatalf("same-named method, unresolved call, and constructor edges = %#v, want 3 conservative method calls and 2 resolved constructors", counts)
	}
}

func TestResolvedCallsRequireExplicitPositionsWhenUnresolvedCallsExist(t *testing.T) {
	entity := commonir.Entity{
		CallSequence: []string{"Dependency", "Dependency", "Dependency"},
		ResolvedCalls: []string{
			"func (*p.Dependency).Dependency()",
			"type p.Dependency struct{}",
		},
	}
	if got := resolvedCallsBySequenceIndex(entity, len(entity.CallSequence)); len(got) != 0 {
		t.Fatalf("ambiguous resolved calls were guessed at positions %#v", got)
	}
	entity.ResolvedCallSequenceIndices = []int{0, 2}
	got := resolvedCallsBySequenceIndex(entity, len(entity.CallSequence))
	if len(got) != 2 || got[0] != entity.ResolvedCalls[0] || got[2] != entity.ResolvedCalls[1] {
		t.Fatalf("resolved call positions = %#v", got)
	}
}
