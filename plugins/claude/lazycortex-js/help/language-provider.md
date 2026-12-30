---
chapter_type: block
summary: "How enabling lazycortex-js makes JavaScript sources readable to other lazycortex plugins that collect Domain and Contract comment blocks."
diagram_spec:
  anchor: "How a request is answered"
  request: "A tool sends the plugin a list of JavaScript files and marker headers; the plugin reads each file, hands the readable ones to a Node parser in one batch, and answers per file with readable, parsed and blocks; a file that cannot be read gets no blocks, a file the parser rejects keeps its blocks without a symbol and with a whole-file digest, and a parser that cannot run fails the whole request."
source_skills:
  - js-blocks-parse.cjs
  - js_blocks.py
  - lazycortex-js
last_regen: 2026-12-30
source_sha: a5adc623ddf1618075224da9a3af5f400e84447e
surface_sha: 9ac630b8be465349a6028262310c4d792bc6850fa08acf63246c0300819bd4ae
code_sha: 63c7e5043a5f9a6c586fea6436b2c5eb57b1cd9f5299c0dda6bd009bc5fed1b8
---
# Language provider: JavaScript as a language other plugins can read

Other lazycortex plugins collect the knowledge you write into code comments: `Domain(...)` blocks that describe a rule or a formula, and `Contract:` blocks that state a promise to callers. They need to know where each block sits, which function or class it belongs to, and whether the code under it has changed. `lazycortex-js` is what lets them do that for JavaScript. There is nothing for you to run: once the plugin is enabled, tooling such as the wiki plugin's domain documents finds and follows your JavaScript blocks the same way it does for other languages.

## What's in this block

**`lazycortex-js`** is the plugin's command-line entry point. It routes the core `knowledge-blocks` request to the code that serves it. The language itself is declared in the `provides_languages` field of the plugin's `.claude-plugin/plugin.json`, which says that the `.js`, `.mjs` and `.cjs` extensions are JavaScript. Other plugins call the entry point for you; you do not invoke it by hand in normal use.

**`js_blocks.py`** serves that request. It receives a list of repository files and the header patterns that open a block, reads each file, and answers per file with the blocks found. Each block carries its marker, the line of its header, the text of its comment lines, the symbol it sits in (such as a class and method name, when there is one) and a digest of the code that owns it. In a parsed file, the digest ignores comments, formatting and spelling that a formatter may rewrite (quoting of a member name, the order of regular-expression flags, stray semicolons), so it changes only when the code under the block changes.

**`js-blocks-parse.cjs`** is the Node helper that does the parsing. It reads the source as an ES module first and as a script when that fails, so CommonJS files are covered too. It uses a vendored copy of the acorn parser, so nothing has to be installed for it.

## How they work together

When a tool asks for the blocks of a set of files, `js_blocks.py` reads them from the repository and passes the text of all readable files to the Node helper in one run. The helper finds every comment that stands alone on its lines, works out the function or class that owns each one, and returns the comments with their owners. `js_blocks.py` then turns runs of adjacent comment lines into blocks: a block starts at a line that matches a marker header and continues while the next line is also a comment line. The first line that is not a comment line ends it, such as a line of code or a blank line between two comments, and so does the next header. An empty line inside a `/* */` comment is still a comment line, so the block runs on through it. It does not matter whether the lines come from a block comment or from `//` comments; a block comment and the line comments right next to it form one block.

A few behaviours are worth knowing, because they decide what other tools see:

- **A file that cannot be read gets no blocks.** A missing file, a path that leaves the repository (a parent step, an absolute path, or a link that resolves outside) and a file that is not valid UTF-8 are answered as unreadable rather than failing the request. For a file in another ASCII-compatible encoding, the answer still lists the marker header lines a lossy read found; for a file that cannot be opened, a path outside the repository, a UTF-16 file, and bytes that are not UTF-8 and hold a zero byte, it says nothing about headers, so a caller can tell a file that names nothing from one that may hold anything.
- **A file that uses syntax outside standard ECMAScript still yields blocks, with less detail.** Decorators, JSX and type annotations cannot be parsed. Such a file is marked as not parsed, its blocks are read line by line from comment shapes, and each block has no symbol and carries a digest of the whole file. A line that merely looks like a comment inside a string may be reported too; the reading may name too much and never too little.
- **One bad file never fails the request.** Every requested file gets an entry, whatever state it is in.
- **A parser that cannot run fails the whole request.** If Node cannot be started, the answer is an error with no files rather than a result that looks parsed or unparsed, so a caller never mistakes a broken setup for "every block changed".
- **A parser that hangs fails the whole request too.** The parser gets 45 seconds for one request. If it has not answered by then, it is stopped and the request is refused with a one-line reason saying the parser did not answer within 45 seconds. The limit sits below the 60 seconds a calling tool waits for the whole answer, so the caller receives a refusal instead of timing out on its own. No file gets a partial answer.

## Where this fits

The provider needs Node 24 or newer on the machine, which the plugin requires anyway for its checkers. It takes the `node` found on `PATH`. To use another executable, or when Node is not on `PATH`, set the `LAZYCORTEX_TOOL_NODE` variable to its path, which then wins over `PATH`; when it names a path that is not a file, the request fails and nothing else is tried in its place. A request that fails reports a one-line reason, for example that Node was not found or is below the required version, or that the parser did not answer within 45 seconds. The last one usually means a very large batch of files or a stuck Node process; retrying with fewer files, or after the machine is less loaded, is the way out.

The blocks themselves are written under the plugin's comment rules; see the `discipline` block for how `Domain(...)` and `Contract:` blocks are written and what the writer agents (`agents` block) produce. To refresh the domain documents built from those blocks, use the wiki plugin's `/lazy-wiki.domain-sync`.

## How a request is answered

```mermaid
%%{init: {'themeVariables':{'background':'transparent','lineColor':'#000','textColor':'#000','edgeLabelBackground':'#fff'},'themeCSS':'.edgeLabel{background-color:transparent!important}.edgeLabel p{background-color:transparent!important}','flowchart':{'diagramPadding':5,'useMaxWidth':true}}}%%
flowchart LR
  toolSendsRequest["Tool sends JavaScript files and marker headers"]
  readFile["Plugin reads each file"]
  fileReadable{"File readable?"}
  unreadableFile["File gets no blocks"]
  parseBatch["Hand readable files to Node parser in one batch"]
  parserRuns{"Parser can run?"}
  failRequest["Fail the whole request"]
  parserAccepts{"Parser accepts file?"}
  parsedFile["Parsed file keeps its blocks"]
  rejectedFile["Rejected file keeps blocks without symbol and with whole-file digest"]
  answerPerFile["Answer per file with readable, parsed and blocks"]

  toolSendsRequest -->|send request| readFile
  readFile -->|check each file| fileReadable
  fileReadable -->|unreadable| unreadableFile
  fileReadable -->|readable| parseBatch
  parseBatch -->|start parser| parserRuns
  parserRuns -->|cannot run| failRequest
  parserRuns -->|runs| parserAccepts
  parserAccepts -->|parsed| parsedFile
  parserAccepts -->|rejected| rejectedFile
  unreadableFile -->|report file| answerPerFile
  parsedFile -->|report file| answerPerFile
  rejectedFile -->|report file| answerPerFile

  classDef entry fill:#1e3a5f,stroke:#4a90e2,color:#fff
  classDef guard fill:#5f4a1e,stroke:#e2a14a,color:#fff
  classDef action fill:#1e5f3a,stroke:#4ae290,color:#fff
  classDef success fill:#0d4d2a,stroke:#4ae290,color:#fff,stroke-width:2px
  classDef error fill:#5f1e1e,stroke:#e24a4a,color:#fff,stroke-width:2px
  class toolSendsRequest entry
  class fileReadable,parserRuns,parserAccepts guard
  class readFile,parseBatch,parsedFile,rejectedFile action
  class answerPerFile success
  class unreadableFile,failRequest error
```

## See also

- `discipline` — the rules and guidelines that say when a `Domain(...)` or `Contract:` block is written.
- `agents` — the writer agents that produce those blocks.
- `install-and-audit` — installing the plugin and verifying that Node and `node_modules` are in place.
