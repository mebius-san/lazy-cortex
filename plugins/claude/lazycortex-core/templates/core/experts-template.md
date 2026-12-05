# <Project> — instructions for experts

<!--
This file holds what every expert job of the project needs in order to work here without anyone to ask, and the
runtime places it in the job's system prompt right after the expert runtime contract. It is written as short
statements an expert acts on, and its size stays small because every request of every job pays for it; the launch
preflight warns above 4 KB. Rules for a conversation with the operator, and anything meant for the operator's own
sessions, belong in the project's CLAUDE.md, which stays out of every job while this file exists.
-->

## Checks and tests

<!--
Optional. When the project has no checks or tests an expert runs, the section is removed together with its heading.
This section lists the commands that check and test changed work, exactly as an expert runs them, and the tools it
must never call directly. Each entry is one command with the moment it runs, in the order an expert runs them. How a
single expert role uses these commands belongs in that expert's aspect, not here.
-->

## Directories

<!--
Optional. When an expert needs no map of the project, the section is removed together with its heading.
This section names the directories an expert reads or writes and what each one holds. Each entry is one directory
with one line on its contents, in the order of the project tree. The rules for what goes into those directories
belong in the conventions section below.
-->

## Project conventions

<!--
Optional. When the project has no conventions beyond the plugins' own rules, the section is removed together with
its heading.
This section holds the rules an expert's output must follow in this project: formats, naming, language, and what
never goes into git. Each entry is one rule an expert can check its output against, grouped by the kind of output it
governs. A convention that only the operator's interactive sessions need belongs in the project's CLAUDE.md.
-->
