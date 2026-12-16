---
description: "View an erdify diagram: HTML in the browser, Mermaid on GitHub, PlantUML online, locally or in VS Code."
---

# Viewing the Diagram

## HTML: open it in the browser

```bash
erdify ./src/database --format html -o erd.html
```

## Mermaid: on GitHub and GitLab

Both render a `mermaid` code block in a Markdown file. `--inject README.md`
writes the diagram into one; see [Output Formats](output-formats.md). Elsewhere,
paste the text at [mermaid.live](https://mermaid.live/).

## PlantUML online

1. Copy the generated `.puml` content
2. Paste at [PlantUML Web Server](http://www.plantuml.com/plantuml/uml/)

## PlantUML locally

```bash
# Install PlantUML (macOS)
brew install plantuml

# Generate PNG
plantuml erd.puml

# Generate SVG
plantuml -tsvg erd.puml
```

## PlantUML in VS Code

Install the [PlantUML extension](https://marketplace.visualstudio.com/items?itemName=jebbs.plantuml) for live preview.
