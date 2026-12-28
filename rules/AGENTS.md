# Antigravity PowerSuite — Autonomous Lazy-Graphify Rule

Whenever working in a workspace or local directory containing source code files (`.py`, `.js`, `.ts`, `.java`, `.cpp`, `.rs`, `.go`, `.cs`, etc.), use the bundled `scripts/lazy-graphify.ps1` wrapper autonomously before answering architectural, dependency, or multi-file questions:

- **Build or incrementally resume/update (AST-only, zero LLM cost):**
  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.gemini\config\plugins\antigravity-powersuite\scripts\lazy-graphify.ps1" -Action ensure -TargetPath "<dir>"
  ```
- **Query / Path / Explain / Impact analysis:**
  - `-Action query -TargetPath "<dir>" -Query "<question>"`
  - `-Action path -TargetPath "<dir>" -From "<A>" -To "<B>"`
  - `-Action explain -TargetPath "<dir>" -Node "<concept>"`
  - `-Action affected -TargetPath "<dir>" -Node "<symbol>"`
- **Zero-cost bypass:** Skip for pure theoretical questions, single-snippet fixes, or directories with no source code. Never scan `node_modules`, `.venv`, `build`, `dist`, `.git`, or `graphify-out`.
