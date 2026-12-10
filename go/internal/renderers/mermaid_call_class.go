package renderers

import (
	"fmt"
	"sort"
	"strings"

	"github.com/tomiya7688/tomiya_code_atlas/internal/generators"
)

func RenderCallGraphMermaid(graph generators.CallGraph, direction string) string {
	if direction == "" {
		direction = "LR"
	}
	lines := []string{"flowchart " + direction}
	nodes := append([]string(nil), graph.Nodes...)
	sort.Strings(nodes)
	references := map[string]string{}
	for _, reference := range graph.References {
		references[reference.Node] = reference.OutputName
	}
	for _, node := range nodes {
		label := node
		if outputName := references[node]; outputName != "" {
			label += "<br/>続き: " + outputName
		}
		lines = append(lines, fmt.Sprintf("    %s[\"%s\"]", callNodeID(node), label))
	}
	for _, edge := range graph.Edges {
		lines = append(lines, fmt.Sprintf("    %s --> %s", callNodeID(edge.Caller), callNodeID(edge.Callee)))
	}
	return strings.Join(lines, "\n") + "\n"
}

func callNodeID(name string) string { return "n_" + nonNodeID.ReplaceAllString(name, "_") }

var visibilityPrefix = map[string]string{"public": "+", "protected": "#", "internal": "~", "private": "-", "unspecified": "~"}
var classRelationLabel = map[string]string{"instantiation": "creates", "method_call": "calls", "type_reference": "typed as", "uses": "uses"}

//	{
//	  責務: [RenderClassDiagramMermaid: class/member/relation logical modelをMermaid classDiagramへ直列化する]
//	}
func RenderClassDiagramMermaid(diagram generators.ClassDiagram) string {
	lines := []string{"classDiagram", "direction LR"}
	ids := map[string]string{}
	for _, node := range diagram.Nodes {
		ids[node.Name] = hashedID("c_", node.Name)
	}
	for _, node := range diagram.Nodes {
		id := ids[node.Name]
		label := escapeQuote(node.Name)
		if node.External && node.ReferenceOutput != "" {
			label += "<br/>続き: " + escapeQuote(node.ReferenceOutput)
		}
		if len(node.Members) == 0 {
			lines = append(lines, fmt.Sprintf("    class %s[\"%s\"]", id, label))
			if node.External {
				lines = append(lines, fmt.Sprintf("    class %s <<external>>", id))
			}
			continue
		}
		lines = append(lines, fmt.Sprintf("    class %s[\"%s\"] {", id, label))
		for _, member := range node.Members {
			prefix := visibilityPrefix[member.Visibility]
			if prefix == "" {
				prefix = "~"
			}
			lines = append(lines, fmt.Sprintf("        %s%s(%s)", prefix, member.Name, strings.Join(member.Parameters, ", ")))
		}
		lines = append(lines, "    }")
	}
	for _, relation := range diagram.Relations {
		source := ids[relation.Source]
		if source == "" {
			source = hashedID("c_", relation.Source)
		}
		target := ids[relation.Target]
		if target == "" {
			target = hashedID("c_", relation.Target)
		}
		if relation.Kind == "inheritance" {
			lines = append(lines, fmt.Sprintf("    %s <|-- %s", target, source))
		} else {
			label := classRelationLabel[relation.Kind]
			if label == "" {
				label = "uses"
			}
			lines = append(lines, fmt.Sprintf("    %s --> %s : %s", source, target, label))
		}
	}
	return strings.Join(lines, "\n") + "\n"
}

//	{
//	  責務: [RenderSequenceDiagramMermaid: ordered participant/message modelをMermaid sequenceDiagramへ直列化する]
//	}
