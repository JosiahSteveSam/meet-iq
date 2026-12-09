# MeetIQ — UI concept

Desktop-first visual exploration of the meeting intelligence workspace. The HTML prototype and screenshots use fictional data; no backend, AI requests, actual audio capture, persistence or full form workflows are implemented.

## Visual direction

- Warm neutral application canvas `#F7F8F7`, white surfaces `#FFFFFF`, sidebar `#F2F5F2`, understated borders `#E3E8E5`.
- Primary green `#176951`, main text `#222B29`, muted text `#6D7773`. Red is reserved for recording/destructive states.
- Inter / system sans-serif; 30px page title, 19px section heading, 14px base body. 7–9px radii, restrained borders, no gradients or ornamental shadows (modal shadow only).
- Persistent left navigation; meeting detail pairs insights with the source transcript; chat pairs the conversation with a source evidence panel.
- Core screens: Home, Meetings, Meeting detail, AI assistant, transcript import, empty workspace. Audio extension: recording and transcript review. Retrieval diagnostics are optional.

## Prototype use

Open `index.html` in a browser, or navigate directly using `#home`, `#library`, `#detail`, `#chat`, `#upload`, `#record`, `#review`, `#empty`. The recording route depicts a simulated in-progress state. Navigation, meeting search, tabs and citation highlights are illustrative; controls with no implementation show a placeholder or navigate to an example. Full transcript and insight examples are supplied for Sprint Planning; other meeting detail screens show illustrative excerpts only. No data is transmitted or saved.

The supplied screenshots are browser renders of the HTML, not AI-generated raster artwork. The screenshots are visual references, not production components. Before implementation, define empty, loading, partial, indexing, failed, retry, disabled capability, deletion and responsive states against the existing product/API specifications. The frontend must use actual API data rather than the prototype fixtures or simulated answers.
