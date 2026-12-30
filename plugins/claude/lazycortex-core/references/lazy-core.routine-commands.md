---
description: How to give a routine a command — when a command and when an expert, which settings file holds it, a full example of an own command, what program it may be, how a plugin declares its routine commands, and what to do when the daemon refuses one.
---
# Routine commands

The daemon is the LazyCortex program that works in the background in one copy of your project, called its checkout. A routine is work the daemon starts on its own: every so often, by a calendar, or when files change. A routine does its work in one of two ways: it runs a **command**, or it gives a job to an **expert**. This page is about commands.

The short answer for a command of your own: run `/lazy-routine.register` in the checkout the daemon runs in. It writes the routine into `.claude/lazy.settings.local.json` and tells you so. Section 3 shows the whole thing.

## 1. A command or an expert

- **The work is always the same steps** — copy files, call a script, run a check: use a command. It is a program; it starts at once, costs nothing and gives the same result each time.
- **The work needs reading and judgement** — sort letters, write a summary, review a text: use an expert. It is a Claude session, started with a written request. Such a routine has `expert` and `request` in place of `command`, and nothing on this page limits it.
- **Both at once** is refused, and so is neither.

## 2. Which file holds the command

There are two settings files in a project:

| File | Who has it | Which commands count from it |
|---|---|---|
| `.claude/lazy.settings.json` | shared, stored in git | only the commands that installed plugins declared as routines |
| `.claude/lazy.settings.local.json` | this machine only, never in git | any command |

- **The command belongs to a plugin** (`["lazycortex-core", "runtime-gc"]`): it goes to the shared file. The plugin's own install skill writes it there, so usually you do nothing.
- **The command is yours** — a script, a program, or a plugin command its plugin did not declare as a routine: it goes to the local file.

The reason is safety. The daemon runs a command with all your rights, outside the sandbox, the fence that keeps an expert's session from touching the rest of your machine. An expert at work can change the shared file, and so can anyone who can push to the repository. If any command counted from there, they could make your machine run anything. The local file is out of their reach: git ignores it, so nobody can push it, and the sandbox does not let an expert write to it. So a command in it is one you allowed yourself. `/lazy-core.install` adds the file to `.gitignore`; in a project where it never ran, add the line `.claude/lazy.settings.local.json` there yourself.

What follows from this:

- The local file is not copied by git. Write the command **in the checkout the daemon runs in**, on that machine. If the daemon works in a separate copy of the project, a command in your working copy does nothing, and no error tells you so. The setting `daemon.run_here` names the machine and the folder; when you run `/lazy-routine.register` elsewhere, it tells you.
- What counts is where the word `command` of this routine stands. If the local file changes only the interval of a shared routine, its shared command still has to be one a plugin declared.
- When both files name a command for one routine, the local one is used, whole.

## 3. An example: your own command

A script `~/bin/backup-notes` copies the notes to another disk. It should run once a day. The script is a plain text file:

```
#!/bin/bash
cp -R "$HOME/Notes" "/Volumes/Backup/"
```

**With the skill.** In the daemon's checkout, start Claude Code and run:

```
/lazy-routine.register
```

Answer the questions: the name `notes.backup`, the type `subprocess`, the interval `86400` (seconds in a day), the command `["~/bin/backup-notes", "--daily"]`. The skill sees that no plugin declared this command, writes the routine to the local file and names the file in its report.

**By hand.** Put this into `.claude/lazy.settings.local.json` of the same checkout. When the file already exists, add only the entry `notes.backup` inside its `routines`, and leave the rest as it is:

```json
{
  "routines": {
    "notes.backup": {
      "type": "subprocess",
      "command": ["~/bin/backup-notes", "--daily"],
      "interval_sec": 86400,
      "timeout_sec": 600
    }
  }
}
```

- `notes.backup` — the name you choose: two words with a dot, what it is about and what it does.
- `type` — when the routine runs. `subprocess` means every so many seconds; `schedule` means by a calendar and takes `cron` in place of `interval_sec`; the other types react to files. All of them: `lazy-core.routine-types-schema.md`.
- `command` — the program first, then each of its arguments as a separate string. It is not a shell line: `|`, `>`, `&&`, `*` and `$NAME` have no special meaning here and reach the program as plain text. Put such a line into a script and name the script.
- `timeout_sec` — how long it may run before it is stopped; 300 seconds when absent.

**Try the program** by itself first: run it in the terminal from the root folder of the checkout. The check below only looks whether it is there.

**Check the routine** with `/lazy-core.doctor`, which names every routine that will not run and says why. The same check by itself is one command. It prints nothing when every routine is in order, and one line per routine whose entry is wrong, whose command is refused, or whose program is not on this machine:

```
"${LAZYCORTEX_PYTHON:-python3}" <core-cli> routine-validate --cwd <checkout>
```

`<core-cli>` is the file `bin/lazycortex-core` of the installed core plugin. The folder of that plugin is the `installPath` of `lazycortex-core@lazycortex` in `~/.claude/plugins/installed_plugins.json`. When the check ends with `JSONDecodeError`, a comma or a bracket is wrong in the settings file you edited last.

**See it run.** The daemon notices the new routine by itself, nothing has to be restarted. The first run comes at once, the next ones after the interval; a run missed while the machine was off comes when the daemon is back. Every run leaves a line in `.logs/lazy-core/runtime/<date>.jsonl` with the routine's name, its exit code and the end of what it printed. A run that failed also opens an incident `routine:notes.backup`, a record in the daemon's error list.

**Change or remove it.** To change it, edit the entry or register it again with `/lazy-routine.register --force`. `/lazy-routine.unregister notes.backup` removes it from both files.

## 4. What program it may be

The first string of `command` is one of:

- **A full path** — `/opt/homebrew/bin/rclone`, or one from your home directory, `~/bin/backup-notes`.
- **A program name** — `rclone`. It is looked up in the daemon's `PATH`, which is often shorter than the one in your terminal. A full path always works.
- **The name of an installed plugin** — `lazycortex-core`, followed by its command. A plugin's name always means the plugin.

A path relative to the project, such as `scripts/backup.sh`, is not accepted.

How the program should behave:

- **Keep it outside the project.** A full path into the project does work, but it is unsafe: an expert can change the files of the checkout, so the script could be rewritten and would then run with all your rights.
- The program starts in the root folder of the checkout. A script needs a first line that names its interpreter (`#!/bin/bash`), or it must be an executable file.
- It ends with exit code 0 when all went well. Any other code is reported as a failure of the routine.
- It leaves the checkout clean. If it changes files that git stores, it commits them itself; uncommitted changes stop the daemon.
- For the types `inbox`, `git` and `md-scan` the daemon adds what it found, such as a file path, after your arguments. What exactly: `lazy-core.routine-types-schema.md`.

## 5. For plugin authors: declaring a routine command

A plugin lists the commands that may run as routines in `.claude-plugin/routines.json`, beside its `plugin.json`:

```json
{
  "commands": [
    ["collect"],
    ["report", "--weekly"],
    ["sync", "{scope-id}"]
  ]
}
```

- Each entry is what follows the plugin's name in `command`. It holds at least one word. With this file in a plugin named `my-plugin`, `["my-plugin", "report", "--weekly"]` runs from the shared settings, and `["my-plugin", "report"]` does not.
- `{scope-id}` stands for one value the project chooses. Write the braces as they are; the name inside is up to you, in small letters, digits and hyphens. The value may hold letters, digits, `.`, `_` and `-`, and starts with a letter, a digit or `_`. So an option (`--help`), a path, an empty string or a string with a space never fits.
- The number of arguments must be the same. A command with and without an option is two entries.
- Declare only what is safe to run at any time with any value that fits, because a job can write such a routine into the shared settings.
- The declaration is read from the **installed** plugin, never from a `plugins/` folder of the project. The one exception is a daemon the plugin's author switched to development mode (`daemon.supervisor.dev_mode` in the local file), which runs the plugins from their sources and reads the declarations there too. A new command works in a project once the plugin version that declares it is installed there, so ship the declaration with the version that registers the routine.

## 6. When the daemon refuses a command

A refusal means that the command stands in the shared file and no installed plugin declared it, or that it is not a list of strings. The refused routine does not run. The daemon goes on, and the other routines run as usual.

You see it in three places:

- **An incident** `routine:<name>` with the cause `routine_command_refused`, in the daemon's error list, also shown on the dashboard when you have one. It is one incident however long the refusal lasts.
- **`/lazy-core.doctor` and `/lazy-core.audit`**, as a finding about the routine.
- **`/lazy-runtime.preflight`**, among the findings about the checkout.

All of them show the same sentence: the routine, its command, the file to write to and the reason. What to do depends on the reason:

| The message says | What to do |
|---|---|
| `its command has to be a list of strings` | Write the program and each argument as separate strings: section 3. |
| `its program was not found on this machine` (the check only) | Correct the path, or install the program or the plugin. A path has to be full (section 4), and each argument is a string of its own (section 3). |
| `its program cannot be started` (the check only) | Make the file executable with `chmod +x`, or correct the first line of the script, which names a program that is not there. |
| `no installed plugin is named 'X'`, and `X` is a program of yours | Move the command to the local file: section 3. |
| `no installed plugin is named 'X'`, and `X` is a plugin | Install or enable the plugin for this project, on the daemon's machine. |
| `the installed X declares no routine commands, update it` | Update the plugin. If its newest version declares none either, move the command to the local file. |
| `the installed X declares no such routine command` | Correct the command, or, when it is right and you want it, move it to the local file. |

- **You do not know the command and nobody here added it**: do not allow it. Remove the routine with `/lazy-routine.unregister` and look in the git history of `.claude/lazy.settings.json` for who wrote it.
- **To move a command**, run `/lazy-routine.register` for the same name with `--force`, or write the entry by hand as in section 3; it is enough to put `command` there, and the other fields are taken from the shared file. The shared entry may stay, because the local command is the one used.
- **The incident closes by itself** on the first pass of the daemon after the fix.
