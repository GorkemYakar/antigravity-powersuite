# Optional Module: Autonomous Lazy-Graphify

This rule is active only if you enabled the optional `lazy-graphify` module and have the upstream [Graphify](https://github.com/Graphify-Labs/graphify) CLI (`graphifyy`) installed.

When working in a directory containing source code files (`.py`, `.js`, `.ts`, `.java`, `.cpp`, `.rs`, `.go`, `.cs`, etc.), run the wrapper before answering architectural, dependency, or multi-file questions:

- **Build or incrementally update (AST-only, zero LLM cost):**
  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.gemini\config\plugins\antigravity-powersuite\scripts\lazy-graphify.ps1" -Action ensure -TargetPath "<dir>"
  ```
- **Query / Path / Explain / Impact analysis:**
  - `-Action query -TargetPath "<dir>" -Query "<question>"`
  - `-Action path -TargetPath "<dir>" -From "<A>" -To "<B>"`
  - `-Action explain -TargetPath "<dir>" -Node "<concept>"`
  - `-Action affected -TargetPath "<dir>" -Node "<symbol>"`

Rules:
- If the script outputs `[GRAPHIFY_STATUS] NOT_INSTALLED`, skip Graphify silently and proceed normally.
- Skip for pure theoretical questions, isolated single-snippet fixes, or directories with no source code.
- Never scan `node_modules`, `.venv`, `build`, `dist`, `.git`, or `graphify-out`.
