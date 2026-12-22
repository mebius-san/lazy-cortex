// ----------------------------------------------------------------------------------------
/**
 * Catalog of the texts of every finding the checker prints, each under a stable id.
 *
 * A rule reports a finding by its id and the values of its placeholders, so the text of a finding is written
 * in one place only.
 */
class Messages
{
  // Text of each finding by its id; a `${name}` placeholder stands for a value the rule supplies.
  static TEMPLATES = Object.freeze({
    // A code line longer than the limit.
    LINE_TOO_LONG: "line exceeds ${limit} chars (${length} chars)",

    // A line indented with a tab.
    INDENT_TABS: "line uses tabs for indentation instead of spaces",
    // A line indented by a single space.
    INDENT_ONE_SPACE: "indentation should use two spaces (found 1 space)",

    // A `catch` clause with an empty body.
    SILENT_CATCH: (
      "silent catch: the handler catches every error and its body is empty"
      + " -- handle or rethrow the error, or add a '// waiver: <reason>' comment to exempt"
    ),
    // A comment that silences a linter or the type checker.
    SUPPRESSION: (
      "error suppression comment found: '${directive}'"
      + " -- fix root cause or add a '// waiver: <reason>' comment to exempt"
    ),

    // A pair of backticks in a comment.
    DOUBLE_BACKTICK: "double backticks found -- use single backticks for inline code references",
    // A path to a spec file in a comment.
    SPEC_LINK_COMMENT: (
      "comment points at the spec file '${path}'"
      + " -- a spec path goes stale when the spec moves; state the rule itself"
    ),
    // A path to a spec file in a documentation block.
    SPEC_LINK_DOC: (
      "doc block points at the spec file '${path}'"
      + " -- a spec path goes stale when the spec moves; state the rule itself"
    ),
    // A comment written in a script no configured language uses.
    LANGUAGE_COMMENT: (
      "comment is not written in a configured language -- '${letter}' is ${script}, allowed: ${languages}"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A documentation block written in a script no configured language uses.
    LANGUAGE_DOC: (
      "doc block is not written in a configured language -- '${letter}' is ${script}, allowed: ${languages}"
      + " (add '// waiver: <reason>' to exempt)"
    ),

    // A marker whose colon ends the comment.
    MARKER_NO_CLAUSE: "marker '// ${marker}:' carries no clause; state what it annotates",
    // A cache declared without an `opt:` marker.
    CACHE_NO_OPT: "cached '${name}' has no '// opt:' clause naming what the cache assumes",
    // A `Contract:` marker with no guarantee under it.
    CONTRACT_NO_BODY: (
      "marker '// Contract:' carries no guarantee text;"
      + " state the guarantee on the following '//' lines"
    ),
    // A `Domain` block filed under the reserved group.
    UNFILED_DOMAIN: (
      "unfiled domain block -- assign a real group from the project's domain groups dictionary;"
      + " /lazy-wiki.knowledge-sweep grows the dictionary and refiles parked blocks"
    ),
    // A knowledge block with no blank line above its marker.
    BLOCK_MARKER_GLUED_ABOVE: (
      "block marker '${marker}' is glued to the line above;"
      + " a block marker is a standalone block -- separate it with a blank line"
    ),
    // A knowledge block with no blank line below its body.
    BLOCK_MARKER_TOUCHES_BELOW: (
      "block opened by '${marker}' touches the code below its body;"
      + " a block marker is a standalone block -- separate it with a blank line"
    ),

    // A block of a function body that opens without a purpose comment.
    NO_PURPOSE_COMMENT: (
      "code block without a purpose comment on its first line"
      + " (a waiver or a tooling directive is not a purpose comment)"
    ),

    // A separator line inside a class or a function.
    SEPARATOR_INSIDE: (
      "separator line inside a class or function"
      + " -- a separator stands between top-level sections only"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A separator line of the wrong width.
    SEPARATOR_WIDTH: "separator line has ${found} dashes (expected ${expected})",

    // A statement that opens its line at another depth than its block gives it.
    INDENT_DEPTH: "indentation should be ${expected} spaces, two deeper than the enclosing block (found ${found})",
    // A one-line object destructuring pattern that is not padded inside its braces.
    PATTERN_BRACE_SPACING: (
      "object destructuring pattern must have one space after '{' and before '}'; an empty pattern is '{}'"
    ),
    // A template literal over several lines that interpolates nothing.
    TEMPLATE_MULTILINE_PLAIN: (
      "multi-line template literal with nothing to interpolate"
      + " -- join one string literal per line with '+' inside parentheses"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A string concatenation over several lines with no parentheses around it.
    CONCAT_NO_PARENTHESES: "string concatenation over several lines must stand inside parentheses",
    // An error or log message that opens with a capitalised word.
    MESSAGE_CAPITAL: (
      "error or log message must start with a lowercase letter"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An error or log message that ends with a period.
    MESSAGE_PERIOD: (
      "error or log message must end without a period"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A suppression directive that is never written.
    SUPPRESSION_BANNED: (
      "suppression directive '${directive}' is never used -- it silences a whole file or outlives its error;"
      + " no waiver lifts it"
    ),
    // A linter directive that names no rule.
    SUPPRESSION_NO_RULE: "suppression directive '${directive}' names no rule -- name the exact rule it silences",
    // A `noinspection` directive with text beside it.
    NOINSPECTION_NOT_STANDALONE: (
      "'// noinspection' must stand alone on its line, with nothing after the inspection name"
    ),
    // A `noinspection` directive nothing explains.
    NOINSPECTION_NO_REASON: "'// noinspection' has no explanation on the comment line directly below it",
    // A `Contract:` marker with text after its colon.
    CONTRACT_MARKER_TEXT: (
      "marker '// Contract:' carries text after its colon;"
      + " the marker stands alone and the guarantee follows on the next '//' lines"
    ),
    // A `Contract:` block at module level.
    CONTRACT_PLACEMENT: (
      "'// Contract:' block outside a body -- a contract stands inside a method, function or class body"
    ),
    // A `Decision:` clause that opens with an unqualified record number.
    DECISION_BARE_LINK: (
      "'// Decision:' links '${link}' without a path;"
      + " a record is linked as '<asset-or-product path>#${link}'"
    ),
    // A `Domain` group that is not lower-case with two or more segments.
    DOMAIN_GROUP_FORMAT: (
      "domain group '${group}' must be lowercase with at least two dot-separated segments, as in 'orders.lifecycle'"
    ),
    // A `Domain` block whose first line is not its title.
    DOMAIN_NO_TITLE: "'// Domain(…):' block has no '// # Title' as the first line after its header",
    // A `Domain` block at module level.
    DOMAIN_PLACEMENT: (
      "'// Domain(…):' block at module level"
      + " -- a domain block stands inside a function, a class body or the literal of an enum or constant"
    ),
    // A `Domain` block that names a code construct.
    DOMAIN_CODE_REFERENCE: (
      "'// Domain(…):' block refers to code ('${reference}') -- describe the domain rule, never the code"
    ),
    // A title or first sentence of a knowledge block that opens with a lower-case letter.
    KNOWLEDGE_TEXT_CAPITAL: (
      "text of a '// ${marker}' block is prose: its title and its sentences start with a capital"
    ),
    // A `catch` without a binding and without a comment above it.
    CATCH_NO_COMMENT: (
      "'catch' without a binding has no comment on the line above it saying why everything is caught"
    ),
    // A parent call that is not a commented block of its own.
    SUPER_CALL_BLOCK: (
      "'super(…)' beside other code is a block of its own: a purpose comment above it and a blank line below it"
    ),
    // A block comment that is not a documentation block.
    PLAIN_BLOCK_COMMENT: (
      "plain '/* … */' block comment -- a comment is written as '//' lines"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A comment on a declaration that opens with a lower-case letter.
    COMMENT_DECLARATION_CAPITAL: "comment on a declaration must start with a capital letter",
    // A comment on a declaration that does not end with a period.
    COMMENT_DECLARATION_PERIOD: "comment on a declaration must end with a period",
    // A comment inside a body that opens with a capitalised word.
    COMMENT_BODY_CAPITAL: (
      "comment inside a body must start with a lowercase letter"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // LaTeX markup in a comment or a documentation block.
    LATEX_MARKUP: "LaTeX markup in a comment -- write the formula as plain prose with backticked names",
    // A phrase that grounds a comment in the example of other code.
    GROUNDING_PHRASE: (
      "comment grounds itself in other code ('${phrase}') -- state the rule itself, or cite with '// ref:'"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An identifier written in a script other than Latin.
    LANGUAGE_IDENTIFIER: (
      "identifier '${name}' is not written in English -- '${letter}' is ${script}"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An error or log message written in a script other than Latin.
    LANGUAGE_MESSAGE: (
      "error or log message is not written in English -- '${letter}' is ${script}"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A class name that is not PascalCase.
    CLASS_NAME_CASE: (
      "class name '${name}' must be PascalCase"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A name that keeps an acronym in capitals.
    ACRONYM_CASE: (
      "name '${name}' keeps an acronym in capitals -- write it as a word, as in 'parseHtml'"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A constant whose name is not upper-case with underscores.
    CONSTANT_CASE: (
      "constant '${name}' must be named in UPPER_SNAKE_CASE"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A caught error bound to another name than `error`.
    CATCH_BINDING_NAME: (
      "caught error is bound to ${name} -- a caught error is always named 'error'"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A local name bound to the instance, its class or its prototype.
    THIS_ALIAS: (
      "local alias of 'this' -- use the accessor directly; a callback that needs 'this' is an arrow function"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An abstract class whose name lacks the prefix.
    BASE_PREFIX: (
      "abstract class '${name}' must carry the 'Base' prefix"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A class derived from an error class whose name lacks the suffix.
    ERROR_SUFFIX: (
      "error class '${name}' must carry the 'Error' suffix"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A bounded type parameter not named after its bound.
    TYPE_PARAM_NAME: (
      "bounded type parameter '${name}' must be named '${expected}'"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A file name that is not lowercase kebab-case.
    FILE_NAME: (
      "file name '${name}' must be lowercase kebab-case"
      + " (add '// waiver: <reason>' on the first line to exempt)"
    ),
    // A file of one class that is not named after it.
    FILE_CLASS_NAME: (
      "file of the single class '${name}' must be named '${expected}'"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A package directory whose name is not lowercase kebab-case.
    DIRECTORY_NAME: (
      "directory name '${name}' must be lowercase kebab-case"
      + " (add '// waiver: <reason>' on the first line of its index file to exempt)"
    ),

    // The type `any` in a documentation block.
    TYPE_ANY: (
      "'any' in a type is forbidden"
      + " -- use a specific type, a type definition, or a type parameter instead"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A star that spells `any` in a type.
    TYPE_STAR: (
      "'*' in a type is forbidden -- it spells 'any'; use a specific type instead"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A question mark that spells `any` in a type.
    TYPE_QUESTION: (
      "'?' as a type is forbidden -- it spells 'any'; use a specific type instead"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A bare `Function` in a type.
    TYPE_FUNCTION: (
      "bare 'Function' in a type is forbidden -- write the signature or name a @callback"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A bare `object` in a type.
    TYPE_OBJECT: (
      "bare 'object' in a type is forbidden -- name the class, the type definition, or the shape"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A cast written as a `@type` block in front of a parenthesised expression.
    TYPE_CAST: (
      "type cast '/** @type {T} */ (…)' is forbidden"
      + " -- narrow with instanceof, typeof or a type predicate"
      + " (add '// waiver: <reason>' to exempt)"
    ),

    // A class member with the wrong number of blank lines above it.
    MEMBER_SPACING: "expected ${expected} blank lines before method '${name}' (found ${found})",
    // A class field with more than one blank line between it and the field above.
    FIELD_SPACING: "expected at most ${expected} blank line before field '${name}' (found ${found})",
    // A top-level class with no separator line above its documentation block.
    CLASS_NO_SEPARATOR: (
      "top-level class '${name}' must open with a separator line glued above its documentation block"
    ),
    // A top-level class with the wrong number of blank lines above its separator.
    CLASS_GAP: (
      "expected ${expected} blank lines before the separator of top-level class '${name}' (found ${found})"
    ),
    // A statement with the wrong number of blank lines between it and the top-level class above it.
    CLASS_GAP_AFTER: "expected ${expected} blank lines after top-level class '${name}' (found ${found})",
    // A separator line between a top-level class and a statement below it that is no class.
    SEPARATOR_AFTER_CLASS: (
      "separator line below top-level class '${name}' in front of a statement that is no class"
      + " -- a separator opens a class only"
    ),
    // A top-level function with the wrong number of blank lines above it.
    FUNCTION_GAP_BEFORE: "expected ${expected} blank lines before top-level function '${name}' (found ${found})",
    // A top-level function with the wrong number of blank lines below it.
    FUNCTION_GAP_AFTER: "expected ${expected} blank lines after top-level function '${name}' (found ${found})",
    // A class declared inside a function with the wrong number of blank lines around it.
    NESTED_CLASS_GAP: (
      "expected ${expected} blank lines around a class declared inside a function (found ${found})"
    ),
    // More than one blank line between two blocks of a function body.
    BLOCK_GAP: "expected 1 blank line between blocks (found ${found})",

    // A wrapped signature whose first parameter left the name line.
    SIGNATURE_FIRST_PARAM: "wrapped signature of '${name}': the first parameter stays on the name line",
    // A wrapped signature with two parameters on one line.
    SIGNATURE_ONE_PER_LINE: "wrapped signature of '${name}': one parameter per line",
    // A wrapped signature whose body opens below the last parameter.
    SIGNATURE_CLOSING: (
      "wrapped signature of '${name}':"
      + " the closing parenthesis and the opening brace stay on the last parameter line"
    ),
    // A wrapped signature with a comma after its last parameter.
    SIGNATURE_TRAILING_COMMA: "wrapped signature of '${name}': no trailing comma after the last parameter",
    // An options object whose first option left the line of the opening brace.
    OPTIONS_FIRST_OPTION: "options of '${name}': the first option stays on the line of the opening brace",
    // An options object with an option that shares a line or stands out of line.
    OPTIONS_ONE_PER_LINE: "options of '${name}': one option per line, aligned under the first option",
    // An options object that closes below its last option.
    OPTIONS_CLOSING: "options of '${name}': the closing brace stays on the line of the last option",
    // An options object with a comma after its last option.
    OPTIONS_TRAILING_COMMA: "options of '${name}': no trailing comma after the last option",

    // A wrapped call whose first argument left the line of the opening parenthesis.
    CALL_FIRST_ARGUMENT: "wrapped call: the first argument stays on the line of the opening parenthesis",
    // A wrapped call whose closing parenthesis stands below its last argument.
    CALL_CLOSING: "wrapped call: the closing parenthesis stays on the line of the last argument",

    // An opening brace that starts a line instead of ending the line that opens its block.
    BRACE_OPENING_LINE: "opening brace starts a line -- it ends the line that opens the block",
    // Code that follows an opening brace on its line.
    BRACE_BODY_LINE: "code follows an opening brace on its line -- the body starts on the line below the brace",
    // A closing brace that shares its line with the code before it.
    BRACE_CLOSING_LINE: "closing brace shares its line with the code before it -- it stands on a line of its own",
    // A clause keyword on the line of the closing brace before it.
    BRACE_CLAUSE_LINE: (
      "'${keyword}' stands on the line of the closing brace before it -- it starts a line of its own"
    ),
    // The opening brace of a class body that does not stand alone under the class header.
    CLASS_BRACE: (
      "opening brace of class '${name}' stands on a line of its own directly under the class header,"
      + " aligned with ${anchor}"
    ),

    // A name longer than the cap.
    NAME_TOO_LONG: (
      "name '${name}' exceeds ${limit} characters (${length} chars)"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A generator whose name does not start with `list`.
    GENERATOR_PREFIX: (
      "generator '${name}' must carry the 'list' prefix"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An asynchronous function whose name does not end in `Async`.
    ASYNC_SUFFIX: (
      "asynchronous function '${name}' must carry the 'Async' suffix"
      + " (add '// waiver: <reason>' to exempt)"
    ),

    // The wrong number of blank lines between the header comment and the first import.
    IMPORT_HEADER_GAP: "expected exactly 1 blank line between copyright comment and imports (found ${found})",
    // An import that stands below a block it belongs above.
    IMPORT_ORDER: "import block order violation: ${group} import after ${floor} block",
    // No blank line between two import blocks.
    IMPORT_GAP_MISSING: "missing blank line before ${group} import block",
    // More than one blank line between two import blocks.
    IMPORT_GAP_EXTRA: "too many blank lines (${found}) before ${group} import block (expected 1)",
    // The wrong number of blank lines between the import block and the code.
    IMPORT_CODE_GAP: "expected exactly 2 blank lines after imports before code/separator (found ${found})",

    // A re-export of every name outside an index file.
    WILDCARD_REEXPORT: "wildcard re-export outside index.js",
    // An import that binds no name.
    SIDE_EFFECT_IMPORT: (
      "side-effect import -- a module is never imported for its effects;"
      + " export what must run and call it"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A project or local import that lists several names on one line.
    IMPORT_MULTI_LINE: (
      "project/local import with multiple items must use multi-line format, one name per line:"
      + " '${names}' from '${specifier}'"
    ),
    // A built-in or package import wrapped over several lines.
    IMPORT_ONE_LINE: "node/third-party import must stay on one line: '${specifier}'",
    // An import bound under another name.
    RENAMED_IMPORT: (
      "renamed import '${exported} as ${bound}' -- a renamed import is a local alias"
      + " (add '// waiver: <reason>' to exempt)"
    ),

    // A built-in module named without its prefix.
    BUILTIN_NO_PREFIX: "Node built-in module '${specifier}' must be imported with the 'node:' prefix",
    // A path specifier with no file extension.
    SPECIFIER_NO_EXTENSION: "import specifier '${specifier}' has no file extension",
    // An import that reaches into another directory past its index file.
    IMPORT_PAST_INDEX: (
      "import from another directory must go through its index file: '${specifier}'"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An import through the index file of the module's own directory.
    IMPORT_OWN_INDEX: (
      "import through the directory's own index file is a cycle -- import the file directly: '${specifier}'"
      + " (add '// waiver: <reason>' to exempt)"
    ),

    // A dynamic `import()`.
    DYNAMIC_IMPORT: (
      "dynamic import() -- all imports are static declarations at module level"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A `require` call inside a function.
    LOCAL_IMPORT: (
      "local (in-function) import -- all imports must be at module level"
      + " (add '// waiver: <reason>' to exempt)"
    ),

    // An import that stands below the first statement of code.
    IMPORT_BELOW_CODE: (
      "import below the first code statement -- all imports stand in the first section of the file"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A separator line between two imports.
    IMPORT_SEPARATOR: "separator line inside the import block -- a separator never stands between imports",
    // A comment between two imports or beside one.
    IMPORT_COMMENT: "comment inside the import block -- imports and import blocks carry no comments",
    // A multi-line import with two names on one line, or a name on the line of a brace.
    IMPORT_NAME_PER_LINE: (
      "multi-line import from '${specifier}': one name per line, the braces on the first and the last line"
    ),
    // A second import of a module the file already imports from.
    IMPORT_DUPLICATE_MODULE: (
      "second import of module '${specifier}' -- add its names to the import on line ${first}"
    ),
    // A namespace import of a module of the project.
    IMPORT_NAMESPACE: (
      "namespace import of project module '${specifier}' -- import the names the file uses"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An import through an alias the settings do not declare.
    IMPORT_ALIAS: (
      "import alias '${specifier}' is not declared -- project imports are relative specifiers;"
      + " list the alias under 'allowed_import_aliases' to allow it"
    ),
    // A second block of type-only imports.
    IMPORT_TYPE_BLOCK_SPLIT: "second type-only import block -- every '@import' tag goes into one block",
    // A tag of the type-only block that stands below a tag it belongs above.
    IMPORT_TYPE_ORDER: "type-only import block order violation: ${group} import after ${floor} import",
    // A name imported by a declaration that only documentation blocks mention.
    IMPORT_TYPE_ONLY_NAME: (
      "'${name}' is imported by a declaration and used only in documentation blocks"
      + " -- import it with an '@import' tag"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A name of the type-only block that the code uses as a value.
    IMPORT_TYPE_AS_VALUE: (
      "'${name}' of the '@import' block is used as a value -- import it by a declaration"
      + " (add '// waiver: <reason>' to exempt)"
    ),

    // A module-level variable declared with `let`.
    MODULE_LET: (
      "module-level 'let ${name}' -- a module holds no mutable variable"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A module-level constant that holds an object or an array left unfrozen.
    MODULE_UNFROZEN: (
      "module-level constant '${name}' holds an unfrozen ${kind} -- wrap it in Object.freeze"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A module-level name that opens with an underscore.
    MODULE_UNDERSCORE: (
      "module-level name '${name}' takes no leading underscore -- visibility is the 'export' keyword"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A constant or a type definition declared below the first class or function of the module.
    MODULE_ORDER: (
      "module-level ${kind} '${name}' stands below the first class or function"
      + " -- constants, type definitions and enums come before them"
    ),
    // An `export { … }` list that stands apart from the declarations it exports.
    EXPORT_LIST: (
      "separate 'export { … }' list -- write 'export' on each declaration"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A module-level function stored in a constant.
    FUNCTION_AS_CONST: (
      "module-level function '${name}' is stored in a constant -- write a function declaration"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A statement of an index file that is not a re-export.
    INDEX_NOT_REEXPORT: (
      "index file holds more than re-exports -- move the code into a module of its own"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An export that carries the name of its own file.
    EXPORT_NAMED_AS_FILE: (
      "export '${name}' is named after its own file -- name it after its class or its action"
      + " (add '// waiver: <reason>' to exempt)"
    ),

    // An enum whose name ends in no approved suffix.
    ENUM_SUFFIX: (
      "enum '${name}' must end with an approved enum suffix: Type, Mode, Phase, State, Level, Layer, Kind, Scope,"
      + " Role, Policy, Category, Depth, Prop, Id or Flags"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An enum member that is not written in upper snake case.
    ENUM_MEMBER_CASE: (
      "enum member '${name}.${member}' must be UPPER_SNAKE_CASE"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An enum with no type definition of its name.
    ENUM_NO_TYPEDEF: "enum '${name}' has no '@typedef' of the same name in its file",
    // An enum with both string and number members.
    ENUM_MIXED_VALUES: "enum '${name}' mixes string and number values",
    // A member of a bitmask enum that is not a power of two of its own.
    ENUM_FLAGS_VALUE: (
      "member '${name}.${member}' of a Flags enum must be a power of two no other member has"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An exported enum declared outside the types file of its directory.
    ENUM_PLACEMENT: (
      "exported enum '${name}' is declared outside the 'types' file of its directory"
      + " (add '// waiver: <reason>' to exempt)"
    ),

    // A field created by an assignment in a method.
    FIELD_UNDECLARED: (
      "field '${name}' of class '${owner}' is created by an assignment -- declare it in the class body"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A field declared below a method.
    FIELD_BELOW_METHOD: "field '${name}' is declared below a method -- fields stand at the top of the class",
    // A static constant declared below an instance field.
    MEMBER_ORDER_STATIC: (
      "static constant '${name}' is declared below an instance field -- static constants come first"
    ),
    // A constructor declared below another method.
    CONSTRUCTOR_ORDER: "constructor is declared below method '${name}' -- the constructor follows the fields",

    // A constructor parameter with a default that is not an option.
    CONSTRUCTOR_DEFAULT_PARAM: (
      "constructor parameter '${name}' has a default and is not an option -- move it into the options object"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A positional parameter whose default is a boolean.
    POSITIONAL_FLAG: (
      "parameter '${name}' of '${owner}' is a positional flag -- a boolean with a default is an option"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An options object followed by another parameter.
    OPTIONS_NOT_LAST: (
      "options object of '${owner}' is not the last parameter"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An options object whose options all have defaults and that has none itself.
    OPTIONS_NO_DEFAULT: (
      "options object of '${owner}': every option has a default, so the object itself takes '= {}'"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An option with no default.
    OPTION_REQUIRED: (
      "option '${name}' of '${owner}' has no default -- a required value is a positional parameter"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // An options parameter received by name and picked apart in the body.
    OPTIONS_NOT_DESTRUCTURED: (
      "parameter '${name}' of '${owner}' is picked apart in the body -- destructure the options in the signature"
      + " (add '// waiver: <reason>' to exempt)"
    ),

    // A test title longer than the cap.
    TEST_TITLE_LONG: "test title '${title}' exceeds ${limit} characters (${length} chars)",
    // A test title with a second subject separator.
    TEST_TITLE_SEPARATOR: "test title '${title}' uses ': ' more than once",
    // A test title another test of the same describe carries.
    TEST_TITLE_DUPLICATE: "test title '${title}' repeats the title of the test on line ${first}",
    // A test title that names the class its describe is titled with.
    TEST_TITLE_REPEATS: "test title '${title}' repeats the describe title '${owner}'",
    // The alias `it` taken from the test runner.
    TEST_ALIAS_IT: "'it' is taken from node:test -- a test is declared with 'test'",
    // A per-test hook taken from the test runner.
    TEST_HOOK: "'${name}' is taken from node:test -- common setup is a builder function the test calls",
    // A describe inside another describe.
    TEST_NESTED_DESCRIBE: "describe is nested inside another describe",
    // The runner-wide mock object used inside a test.
    TEST_MOCK_GLOBAL: (
      "the 'mock' object of node:test is used in a test body -- mock through the test context ('ctx.mock')"
    ),
    // A describe with no unit comment above it.
    TEST_NO_UNIT_COMMENT: "describe has no '// Test unit for <name>.' comment directly above it",
    // A test with no behaviour comment above it.
    TEST_NO_TEST_COMMENT: "test has no '// Test that <behaviour>.' comment directly above it",
    // An assertion without a message.
    TEST_ASSERT_NO_MESSAGE: "assertion '${call}' carries no message as its last argument",
    // An error assertion whose expectation is not a validator object.
    TEST_THROWS_VALIDATOR: "'${call}' expects a validator object with 'name' and 'message' as its second argument",
    // A test file directly in the test root.
    TEST_IN_ROOT: (
      "test file sits directly in the test root -- put it under 'tests/<module>/'"
      + " (add '// waiver: <reason>' on the first line to exempt)"
    ),
    // A test file outside the test tree.
    TEST_OUTSIDE_TESTS: (
      "test file is not under a 'tests/<module>/' directory"
      + " (add '// waiver: <reason>' on the first line to exempt)"
    ),

    // A line of a documentation block longer than the limit.
    DOC_LINE_TOO_LONG: "doc block line exceeds ${limit} chars in '${name}' (${length} chars)",

    // A documentation block written on one line.
    D1_SINGLE_LINE: (
      "single-line doc block in '${name}'; put the opening /** and the closing */ on lines of their own"
    ),
    // Text beside the opening delimiter of a documentation block.
    D1_OPENING_TEXT: (
      "text on the opening line of the doc block in '${name}'; put the opening /** on its own line"
    ),
    // Text beside the closing delimiter of a documentation block.
    D1_CLOSING_TEXT: (
      "text on the closing line of the doc block in '${name}'; put the closing */ on its own line"
    ),

    // An empty line directly under the opening delimiter.
    DOC_EMPTY_AFTER_OPENING: "empty line after the opening /** of the doc block in '${name}'",
    // An empty line directly above the closing delimiter.
    DOC_EMPTY_BEFORE_CLOSING: "empty line before the closing */ of the doc block in '${name}'",
    // A prose section with no empty line above it.
    DOC_SECTION_NOT_SET_APART: "section '${section}' must have empty line before it in '${name}'",
    // Tags that are not set apart from the prose by one empty line.
    DOC_TAGS_NOT_SET_APART: "tags must be separated from the prose by exactly one empty line in '${name}'",
    // An empty line inside the tag group.
    DOC_EMPTY_BETWEEN_TAGS: "empty line between the tags of the doc block in '${name}'",

    // A tag no documentation block uses.
    DOC_UNKNOWN_TAG: "tag '${tag}' is not one a doc block uses, in '${name}'",
    // A section or tag that stands below one it belongs above.
    DOC_SECTION_ORDER: "section '${section}' should come before '${other}' in '${name}'",

    // A bulleted section with a line that belongs to no item.
    DOC_SECTION_NOT_BULLETED: "'${section}' section must use bulleted list (- ) in '${name}'",
    // A definition section with a bullet in front of a label.
    DOC_LABEL_BULLETED: "'${section}' section must not use bullets for definition names in '${name}'",

    // A tag that states no braced type.
    DOC_TAG_NO_TYPE: "tag '${tag}' in '${name}' carries no braced type",
    // A hyphen in front of the description of a tag that takes none.
    DOC_TAG_STRAY_HYPHEN: "tag '${tag}' in '${name}' takes no hyphen before its description",
    // An options head line that carries a hyphen or a description.
    DOC_OPTIONS_HEAD: (
      "tag '${tag}' in '${name}': the options head line reads '@param {object} [options]',"
      + " with no hyphen and no description"
    ),
    // A named tag that does not follow the documenting form.
    DOC_TAG_FORM: "tag '${tag}' in '${name}' must read '${tag} {T} name - Description.'",
    // A tag with a bullet or a dash in front of it.
    DOC_TAG_PREFIXED: "tag '${tag}' in '${name}' takes no bullet or other prefix in front of it",
    // A prose title that stands where a tag belongs.
    DOC_TITLE_FOR_TAG: "prose section '${section}:' in '${name}'; use the tag '${tag}'",

    // A documentation block that lists fields.
    D2_FIELD_LIST: (
      "field list '${section}' in the doc block of '${name}';"
      + " document each field at its declaration"
    ),

    // A function that returns a value and documents none.
    D4_MISSING_RETURNS: "missing '@returns' in '${name}' (the function returns a value)",
    // A function that documents a returned value and returns none.
    D4_EXTRA_RETURNS: "'@returns' in '${name}' but the function returns no value",
    // A function that yields and documents no yielded value.
    D4_MISSING_YIELDS: "missing '@yields' in '${name}' (the function yields values)",
    // A function that documents yielded values and yields nothing.
    D4_EXTRA_YIELDS: "'@yields' in '${name}' but the function yields nothing",

    // A getter that carries a tag its kind never takes.
    GETTER_BANNED_TAG: "getter '${name}' must not carry '${tag}'",
    // A setter that carries a tag its kind never takes.
    SETTER_BANNED_TAG: "setter '${name}' must not carry '${tag}'",
    // A constructor that carries a tag its kind never takes.
    CONSTRUCTOR_BANNED_TAG: "constructor '${name}' must not carry '${tag}'",
    // A getter that states no type.
    GETTER_NO_TYPE: "getter '${name}' must carry '@type'",
    // A setter that does not document exactly one parameter.
    SETTER_ONE_PARAM: "setter '${name}' must carry one '@param'",
    // A field block with a section or tag a field does not take.
    FIELD_TAG: (
      "field '${name}' takes only '@protected', '@override', '@deprecated' and '@type' in its doc block"
      + " (found '${section}')"
    ),

    // A phrase the project bans in documentation blocks.
    D5_BANNED_PHRASE: "banned doc block phrase in '${name}': '${phrase}'",
    // An opener that narrates how the code works.
    DOC_NARRATION: (
      "implementation detail phrase in doc block of '${name}': '${phrase}' -- describe WHAT, not HOW"
    ),
    // A comment marker inside a documentation block.
    D7_MARKER: "marker '${marker}' inside doc block of '${name}'; markers belong in code comments",
    // A private or protected name in the caller-facing prose of a public declaration.
    D9_HIDDEN_NAME: "private internal '${hidden}' referenced in doc block of '${name}'",

    // A class, function, method, accessor or enum with no documentation block above it.
    DOC_BLOCK_MISSING: "${kind} '${name}' has no documentation block",
    // A class field with neither a comment nor a block above it.
    FIELD_NO_COMMENT: "field '${name}' has neither a field comment nor a field block above it",
    // A module-level constant with neither a comment nor a block above it.
    CONSTANT_NO_COMMENT: "module-level constant '${name}' has neither a comment nor a documentation block above it",
    // An enum member with no comment on the line above it.
    ENUM_MEMBER_NO_COMMENT: "member '${member}' of enum '${name}' has no comment on the line above it",
    // An index file that opens with no module block.
    DOC_MODULE_BLOCK_MISSING: "index file must open with a module documentation block",
    // A documentation block above a function defined inside another function.
    DOC_BLOCK_INNER_FUNCTION: (
      "function '${name}' is defined inside another function and takes no documentation block"
    ),
    // A documentation block followed by a blank line where a declaration should be glued to it.
    DOC_BLOCK_DETACHED: (
      "doc block is glued to nothing; no blank line stands between a doc block and the declaration it documents"
    ),

    // A module block with no empty line below it.
    DOC_MODULE_NOT_SET_APART: "module doc block must be followed by an empty line",
    // A type definition block glued to the code above or below it.
    DOC_TYPEDEF_NOT_SET_APART: (
      "type definition block of '${name}' must stand alone, an empty line above it and below it"
    ),
    // A block that defines more than one type.
    DOC_TYPEDEF_COUNT: "doc block of '${name}' defines a second type; one '@typedef' or '@callback' per block",
    // A type definition whose name is not PascalCase.
    DOC_TYPEDEF_NAME: "type definition '${name}' must be named in PascalCase",
    // A type definition tag that names no type.
    DOC_TYPEDEF_NO_NAME: "tag '${tag}' names no type; it reads '@typedef {T} Name' or '@callback Name'",
    // A property line outside an object type definition.
    DOC_PROPERTY_NOT_OBJECT: "'@property' in '${name}' belongs under '@typedef {object} Name'",
    // A parameter or result line outside a callback definition.
    DOC_PARAM_NOT_CALLBACK: "'${tag}' in '${name}' belongs under '@callback Name'",
    // A type definition paired with an enum whose Summary is not the fixed sentence.
    DOC_ENUM_TYPEDEF_SUMMARY: (
      "type definition '${name}' is paired with the enum of the same name; its summary reads"
      + " 'One member of `${name}`.'"
    ),

    // A block that opens with a section or a tag instead of a Summary.
    DOC_NO_SUMMARY: "doc block of '${name}' has no summary line",
    // A Summary that runs on to a second line.
    DOC_SUMMARY_NOT_SET_APART: "summary of '${name}' must be one line followed by an empty line",
    // A Summary that starts with a lowercase letter.
    DOC_SUMMARY_CASE: "summary of '${name}' must start with a capital letter",
    // A Summary that does not end with a period.
    DOC_SUMMARY_NO_PERIOD: "summary of '${name}' must end with a period",
    // A Summary that opens by naming its own kind.
    DOC_SUMMARY_SELF_REFERENCE: "summary of '${name}' opens with '${phrase}'; say what it is or does",
    // A paragraph of the Scope that does not end with a period.
    DOC_SCOPE_NO_PERIOD: "paragraph in the doc block of '${name}' must end with a period",
    // An item of a bulleted section that does not end with a period.
    DOC_BULLET_NO_PERIOD: "item of section '${section}' in '${name}' must end with a period",
    // A tag description that does not end with a period.
    DOC_TAG_NO_PERIOD: "description of tag '${tag}' in '${name}' must end with a period",

    // A prose section the kind of declaration does not take.
    DOC_SECTION_NOT_ALLOWED: "section '${section}' does not belong in the doc block of ${kind} '${name}'",
    // A tag the kind of declaration does not take.
    DOC_TAG_NOT_ALLOWED: "tag '${tag}' does not belong in the doc block of ${kind} '${name}'",
    // A title line that names no section a block has.
    DOC_CUSTOM_SECTION: "'${section}:' in '${name}' is not a section a doc block has",
    // Section text that is not indented under its title.
    DOC_SECTION_INDENT: "text of section '${section}' in '${name}' must be indented two spaces under its title",
    // A line of a block that does not open with the star leader.
    DOC_LINE_LEADER: "line of the doc block in '${name}' must start with ' * '",

    // A deprecation that names no replacement.
    DOC_DEPRECATED_NO_SENTENCE: "tag '@deprecated' in '${name}' must say what to use instead",
    // A description on a tag that takes none.
    DOC_TAG_NO_DESCRIPTION: "tag '${tag}' in '${name}' takes no description",
    // A thrown error whose condition does not open with `If`.
    DOC_THROWS_NO_IF: "tag '@throws' in '${name}' must read '@throws {ErrorClass} If <condition>.'",
    // A continuation line of a tag that is not indented two spaces.
    DOC_TAG_CONTINUATION_INDENT: (
      "continuation line of tag '${tag}' in '${name}' must be indented two spaces relative to the tag"
    ),
    // A description that opens by restating the type of its tag.
    DOC_TYPE_RESTATED: (
      "description of tag '${tag}' in '${name}' restates the type ('${phrase}'); say what the value means"
    ),

    // A parameter no tag documents.
    DOC_PARAM_MISSING: "parameter '${param}' of '${name}' has no '@param' tag",
    // A tag that documents no parameter of the signature.
    DOC_PARAM_UNKNOWN: "'@param ${param}' in '${name}' names no parameter of the signature",
    // A second tag for one parameter.
    DOC_PARAM_DUPLICATE: "'@param ${param}' in '${name}' documents a parameter a tag above already documents",
    // Tags that do not follow the order of the signature.
    DOC_PARAM_ORDER: (
      "'@param' tags of '${name}' must follow the signature order: '${param}' stands where '${expected}' belongs"
    ),
    // A parameter with a default whose tag does not mark it optional.
    DOC_PARAM_NOT_OPTIONAL: "parameter '${param}' of '${name}' has a default; its tag names it '[${param}]'",

    // A protected member whose block lacks the tag.
    DOC_PROTECTED_MISSING: "protected member '${name}' must carry '@protected' in its documentation block",
    // The protected tag on a member whose name does not carry the prefix.
    DOC_PROTECTED_NO_PREFIX: "'@protected' on '${name}', whose name has no '_' prefix",
    // A method of an abstract class that only throws and lacks the tag.
    DOC_ABSTRACT_MISSING: "'${name}' only throws in an abstract class; it must carry '@abstract'",
    // The abstract tag on a method whose body does more than throw.
    DOC_ABSTRACT_BODY: "'@abstract' on '${name}', whose body is not a single throw",
    // The abstract tag on a private member.
    DOC_ABSTRACT_PRIVATE: "'@abstract' on private member '${name}'; an abstract method is public or protected",
    // A class with an abstract method that lacks the tag itself.
    DOC_ABSTRACT_CLASS: "class '${name}' declares the abstract method '${method}' and must carry '@abstract'",

    // A number or string with a meaning written inline.
    MAGIC_LITERAL: (
      "magic literal ${literal} -- move it to an enum or a constant"
      + " (add '// waiver: <reason>' to exempt)"
    ),
    // A probed property name that occurs nowhere in the project.
    PROBE_NAME_MISSING: "name reference ${names} not found in the project -- typo or stale reference?",
    // A callee-side waiver that stands in a wrong place.
    CALLERS_WAIVER_MISPLACED: (
      "misplaced jscf-external-callers-may-inline-literals waiver"
      + " -- must be a standalone comment line inside a function/method body,"
      + " or directly in a class body (not nested in a method)"
    ),
    // A callee-side waiver that states no reason.
    CALLERS_WAIVER_NO_REASON: (
      "jscf-external-callers-may-inline-literals waiver must have a non-empty reason after `--`"
    ),
  });

  // Name of each check by the ids of the findings it reports; every id belongs to exactly one check, and a finding
  // line names the check of its id.
  static CHECKS = Object.freeze(Object.fromEntries(Object.entries({
    // Rule 'Code Formatting' of the coding canon.
    "line-length": [ "LINE_TOO_LONG", "DOC_LINE_TOO_LONG" ],
    // Rule 'Code Formatting' of the coding canon.
    "indent": [ "INDENT_TABS", "INDENT_ONE_SPACE", "INDENT_DEPTH" ],
    // Rule 'Code Formatting' of the coding canon.
    "pattern-spacing": [ "PATTERN_BRACE_SPACING" ],
    // Rule 'Code Formatting' of the coding canon.
    "brace-style": [
      "BRACE_OPENING_LINE",
      "BRACE_BODY_LINE",
      "BRACE_CLOSING_LINE",
      "BRACE_CLAUSE_LINE",
      "CLASS_BRACE",
    ],
    // Rule 'Long String Formatting' of the coding canon.
    "long-string": [ "TEMPLATE_MULTILINE_PLAIN", "CONCAT_NO_PARENTHESES" ],
    // Rule 'Separator line rules' of the coding canon.
    "separator-line": [
      "SEPARATOR_INSIDE",
      "SEPARATOR_WIDTH",
      "CLASS_NO_SEPARATOR",
      "SEPARATOR_AFTER_CLASS",
      "IMPORT_SEPARATOR",
    ],
    // Rule 'Blank line rules' of the coding canon.
    "blank-line-gap": [
      "CLASS_GAP",
      "CLASS_GAP_AFTER",
      "FUNCTION_GAP_BEFORE",
      "FUNCTION_GAP_AFTER",
      "NESTED_CLASS_GAP",
      "BLOCK_GAP",
      "MEMBER_SPACING",
      "FIELD_SPACING",
    ],
    // Rule 'Blank line rules' (import block) of the coding canon.
    "import-gap": [ "IMPORT_HEADER_GAP", "IMPORT_GAP_MISSING", "IMPORT_GAP_EXTRA", "IMPORT_CODE_GAP" ],
    // Rule 'Function/Method Signatures' of the coding canon.
    "signature-shape": [
      "SIGNATURE_FIRST_PARAM",
      "SIGNATURE_ONE_PER_LINE",
      "SIGNATURE_CLOSING",
      "SIGNATURE_TRAILING_COMMA",
      "OPTIONS_FIRST_OPTION",
      "OPTIONS_ONE_PER_LINE",
      "OPTIONS_CLOSING",
      "OPTIONS_TRAILING_COMMA",
      "CALL_FIRST_ARGUMENT",
      "CALL_CLOSING",
    ],
    // Rule 'Error handling' of the coding canon.
    "silent-catch": [ "SILENT_CATCH" ],
    // Rules 'Error Suppression' of the coding canon and 'Suppression directives' of the comment canon.
    "suppression": [
      "SUPPRESSION",
      "SUPPRESSION_NO_RULE",
      "SUPPRESSION_BANNED",
      "NOINSPECTION_NOT_STANDALONE",
      "NOINSPECTION_NO_REASON",
    ],
    // Rules 'Marker clauses', 'Contract blocks', 'Domain blocks', 'Block markers' of the comment canon.
    "marker-clause": [
      "MARKER_NO_CLAUSE",
      "DECISION_BARE_LINK",
      "CONTRACT_PLACEMENT",
      "CONTRACT_MARKER_TEXT",
      "CONTRACT_NO_BODY",
      "UNFILED_DOMAIN",
      "DOMAIN_NO_TITLE",
      "DOMAIN_CODE_REFERENCE",
      "DOMAIN_GROUP_FORMAT",
      "DOMAIN_PLACEMENT",
      "BLOCK_MARKER_GLUED_ABOVE",
      "BLOCK_MARKER_TOUCHES_BELOW",
    ],
    // Rule 'Caches' of the comment canon.
    "cache-marker": [ "CACHE_NO_OPT" ],
    // Rule 'Purpose comment' of the comment canon.
    "block-comment": [ "NO_PURPOSE_COMMENT" ],
    // Rule 'Clause comments' of the comment canon.
    "clause-comment": [ "CATCH_NO_COMMENT" ],
    // Rule 'Constructor blocks' of the comment canon.
    "super-call-block": [ "SUPER_CALL_BLOCK" ],
    // Rule 'Source Language' of the coding canon.
    "language": [ "LANGUAGE_COMMENT", "LANGUAGE_DOC", "LANGUAGE_IDENTIFIER", "LANGUAGE_MESSAGE" ],
    // Rule 'Error Messages' of the coding canon.
    "message-form": [ "MESSAGE_CAPITAL", "MESSAGE_PERIOD" ],
    // Rule 'Comment form' of the comment canon.
    "comment-form": [ "PLAIN_BLOCK_COMMENT" ],
    // Rule 'Capitalization by position' of the comment canon.
    "comment-capitalization": [
      "COMMENT_DECLARATION_CAPITAL",
      "COMMENT_DECLARATION_PERIOD",
      "COMMENT_BODY_CAPITAL",
      "KNOWLEDGE_TEXT_CAPITAL",
    ],
    // Rule 'Markup' of the comment canon.
    "comment-markup": [ "LATEX_MARKUP", "DOUBLE_BACKTICK" ],
    // Rule 'Spec links' of the comment canon.
    "spec-link": [ "SPEC_LINK_COMMENT", "SPEC_LINK_DOC" ],
    // Rule 'Grounding' of the comment canon.
    "grounding-phrase": [ "GROUNDING_PHRASE" ],
    // Rule 'D1' of the documenting canon.
    "doc-delimiters": [ "D1_SINGLE_LINE", "D1_OPENING_TEXT", "D1_CLOSING_TEXT", "DOC_LINE_LEADER" ],
    // Rule 'Summary' of the documenting canon.
    "doc-summary": [
      "DOC_NO_SUMMARY",
      "DOC_SUMMARY_NOT_SET_APART",
      "DOC_SUMMARY_CASE",
      "DOC_SUMMARY_NO_PERIOD",
      "DOC_SUMMARY_SELF_REFERENCE",
    ],
    // Rule 'Sentences' of the documenting canon.
    "doc-sentence-period": [ "DOC_SCOPE_NO_PERIOD", "DOC_BULLET_NO_PERIOD", "DOC_TAG_NO_PERIOD" ],
    // Rule 'D2' of the documenting canon.
    "doc-field-list": [ "D2_FIELD_LIST" ],
    // Rule 'D4' of the documenting canon.
    "doc-returns": [ "D4_MISSING_RETURNS", "D4_EXTRA_RETURNS", "D4_MISSING_YIELDS", "D4_EXTRA_YIELDS" ],
    // Rule 'D5' of the documenting canon.
    "doc-banned-phrase": [ "D5_BANNED_PHRASE" ],
    // Rule 'D7' of the documenting canon.
    "doc-marker": [ "D7_MARKER" ],
    // Rule 'D9' of the documenting canon.
    "doc-hidden-name": [ "D9_HIDDEN_NAME" ],
    // Rule 'Order' of the documenting canon.
    "doc-section-order": [ "DOC_SECTION_ORDER" ],
    // Rule 'Tag set' of the documenting canon.
    "doc-tag-set": [ "DOC_UNKNOWN_TAG" ],
    // Rule 'Per-kind content' of the documenting canon.
    "doc-kind-content": [
      "DOC_SECTION_NOT_ALLOWED",
      "DOC_TAG_NOT_ALLOWED",
      "DOC_CUSTOM_SECTION",
      "DOC_TITLE_FOR_TAG",
      "FIELD_TAG",
    ],
    // Rule 'Formatting' of the documenting canon.
    "doc-section-format": [ "DOC_SECTION_NOT_BULLETED", "DOC_LABEL_BULLETED", "DOC_SECTION_INDENT" ],
    // Rule 'Blank lines' of the documenting canon.
    "doc-blank-lines": [
      "DOC_EMPTY_AFTER_OPENING",
      "DOC_EMPTY_BEFORE_CLOSING",
      "DOC_SECTION_NOT_SET_APART",
      "DOC_TAGS_NOT_SET_APART",
      "DOC_EMPTY_BETWEEN_TAGS",
    ],
    // Rule 'Tag forms' of the documenting canon.
    "doc-tag-form": [
      "DOC_TAG_NO_TYPE",
      "DOC_TAG_FORM",
      "DOC_TAG_STRAY_HYPHEN",
      "DOC_TAG_PREFIXED",
      "DOC_OPTIONS_HEAD",
      "DOC_DEPRECATED_NO_SENTENCE",
      "DOC_TAG_NO_DESCRIPTION",
      "DOC_THROWS_NO_IF",
      "DOC_TAG_CONTINUATION_INDENT",
    ],
    // Rule '@param' of the documenting canon.
    "doc-param": [
      "DOC_PARAM_MISSING",
      "DOC_PARAM_UNKNOWN",
      "DOC_PARAM_DUPLICATE",
      "DOC_PARAM_ORDER",
      "DOC_PARAM_NOT_OPTIONAL",
    ],
    // Rule 'Accessors' of the documenting canon.
    "doc-accessor": [
      "GETTER_NO_TYPE",
      "GETTER_BANNED_TAG",
      "SETTER_ONE_PARAM",
      "SETTER_BANNED_TAG",
      "CONSTRUCTOR_BANNED_TAG",
    ],
    // Rule 'Modifier tags' of the documenting canon.
    "doc-modifier-tag": [
      "DOC_PROTECTED_MISSING",
      "DOC_PROTECTED_NO_PREFIX",
      "DOC_ABSTRACT_MISSING",
      "DOC_ABSTRACT_BODY",
      "DOC_ABSTRACT_PRIVATE",
      "DOC_ABSTRACT_CLASS",
    ],
    // Rule 'Type definitions' of the documenting canon.
    "doc-typedef": [
      "DOC_TYPEDEF_COUNT",
      "DOC_TYPEDEF_NAME",
      "DOC_TYPEDEF_NO_NAME",
      "DOC_PROPERTY_NOT_OBJECT",
      "DOC_PARAM_NOT_CALLBACK",
      "DOC_ENUM_TYPEDEF_SUMMARY",
    ],
    // Rule 'Narration' of the documenting canon.
    "doc-narration": [ "DOC_NARRATION" ],
    // Rule 'Restated type' of the documenting canon.
    "doc-type-restated": [ "DOC_TYPE_RESTATED" ],
    // Rule 'Presence' of the documenting canon.
    "doc-presence": [
      "DOC_BLOCK_MISSING",
      "FIELD_NO_COMMENT",
      "CONSTANT_NO_COMMENT",
      "ENUM_MEMBER_NO_COMMENT",
      "DOC_MODULE_BLOCK_MISSING",
    ],
    // Rule 'Placement' of the documenting canon.
    "doc-placement": [
      "DOC_BLOCK_DETACHED",
      "DOC_BLOCK_INNER_FUNCTION",
      "DOC_MODULE_NOT_SET_APART",
      "DOC_TYPEDEF_NOT_SET_APART",
    ],
    // Rule 'Magic Literals' of the coding canon.
    "magic-literal": [
      "MAGIC_LITERAL",
      "PROBE_NAME_MISSING",
      "CALLERS_WAIVER_MISPLACED",
      "CALLERS_WAIVER_NO_REASON",
    ],
    // Rule 'Variables and Attributes' of the coding canon.
    "constant-case": [ "CONSTANT_CASE" ],
    // Rule 'Classes (naming)' of the coding canon.
    "class-name-case": [ "CLASS_NAME_CASE", "ACRONYM_CASE" ],
    // Rule 'Classes (naming)' of the coding canon.
    "role-prefix-suffix": [ "BASE_PREFIX", "ERROR_SUFFIX" ],
    // Rule 'Classes (naming)' of the coding canon.
    "type-param-name": [ "TYPE_PARAM_NAME" ],
    // Rule 'Variables and Attributes' of the coding canon.
    "catch-binding-name": [ "CATCH_BINDING_NAME" ],
    // Rule 'Code Quality Rules' of the coding canon.
    "this-alias": [ "THIS_ALIAS" ],
    // Rule 'File Names' of the coding canon.
    "file-name": [ "FILE_NAME", "DIRECTORY_NAME", "FILE_CLASS_NAME" ],
    // Rule 'Bare Function, object and any in Types' of the coding canon.
    "type-ban": [ "TYPE_ANY", "TYPE_STAR", "TYPE_QUESTION", "TYPE_FUNCTION", "TYPE_OBJECT" ],
    // Rule 'Type Casting' of the coding canon.
    "type-cast": [ "TYPE_CAST" ],
    // Rule 'Import Organization' of the coding canon.
    "type-only-import": [
      "IMPORT_TYPE_ONLY_NAME",
      "IMPORT_TYPE_AS_VALUE",
      "IMPORT_TYPE_BLOCK_SPLIT",
      "IMPORT_TYPE_ORDER",
    ],
    // Rule 'Import Order and Grouping' of the coding canon.
    "import-order": [ "IMPORT_ORDER", "IMPORT_BELOW_CODE" ],
    // Rule 'Import Organization' of the coding canon.
    "import-layout": [ "IMPORT_MULTI_LINE", "IMPORT_ONE_LINE", "IMPORT_NAME_PER_LINE" ],
    // Rule 'Imports' of the comment canon.
    "import-comment": [ "IMPORT_COMMENT" ],
    // Rule 'Import Organization' of the coding canon.
    "import-duplicate": [ "IMPORT_DUPLICATE_MODULE" ],
    // Rule 'Import Organization' of the coding canon.
    "import-specifier": [ "BUILTIN_NO_PREFIX", "SPECIFIER_NO_EXTENSION" ],
    // Rule 'Import Organization' of the coding canon.
    "import-index": [ "IMPORT_PAST_INDEX", "IMPORT_OWN_INDEX" ],
    // Rule 'Import Organization' of the coding canon.
    "import-form": [
      "SIDE_EFFECT_IMPORT",
      "RENAMED_IMPORT",
      "DYNAMIC_IMPORT",
      "LOCAL_IMPORT",
      "IMPORT_NAMESPACE",
      "IMPORT_ALIAS",
    ],
    // Rule 'index.js File Patterns' of the coding canon.
    "index-reexport": [ "WILDCARD_REEXPORT", "INDEX_NOT_REEXPORT", "EXPORT_NAMED_AS_FILE" ],
    // Rule 'Module Structure' of the coding canon.
    "module-structure": [
      "MODULE_LET",
      "MODULE_UNFROZEN",
      "MODULE_UNDERSCORE",
      "MODULE_ORDER",
      "FUNCTION_AS_CONST",
      "EXPORT_LIST",
    ],
    // Rule 'Enums' of the coding canon.
    "enum-shape": [
      "ENUM_SUFFIX",
      "ENUM_MEMBER_CASE",
      "ENUM_NO_TYPEDEF",
      "ENUM_MIXED_VALUES",
      "ENUM_FLAGS_VALUE",
      "ENUM_PLACEMENT",
    ],
    // Rule 'Method Organization' of the coding canon.
    "member-order": [ "FIELD_BELOW_METHOD", "MEMBER_ORDER_STATIC", "CONSTRUCTOR_ORDER" ],
    // Rule 'Fields' of the coding canon.
    "field-declared": [ "FIELD_UNDECLARED" ],
    // Rule 'Options Object -- Selection Rules' of the coding canon.
    "options-object": [ "OPTIONS_NOT_LAST", "OPTION_REQUIRED", "OPTIONS_NO_DEFAULT", "OPTIONS_NOT_DESTRUCTURED" ],
    // Rule 'Parameter Design' of the coding canon.
    "positional-flag": [ "POSITIONAL_FLAG" ],
    // Rule 'Parameter Design' of the coding canon.
    "constructor-default-param": [ "CONSTRUCTOR_DEFAULT_PARAM" ],
    // Rule 'Naming' of the coding canon.
    "name-length": [ "NAME_TOO_LONG" ],
    // Rule 'Methods and Functions (naming)' of the coding canon.
    "function-prefix-suffix": [ "GENERATOR_PREFIX", "ASYNC_SUFFIX" ],
    // Rule 'Checker Mapping' of the testing canon.
    "test-location": [ "TEST_OUTSIDE_TESTS", "TEST_IN_ROOT" ],
    // Rule 'Checker Mapping' of the testing canon.
    "test-nested-describe": [ "TEST_NESTED_DESCRIBE" ],
    // Rule 'Checker Mapping' of the testing canon.
    "test-alias-it": [ "TEST_ALIAS_IT" ],
    // Rule 'Checker Mapping' of the testing canon.
    "test-title": [ "TEST_TITLE_LONG", "TEST_TITLE_SEPARATOR", "TEST_TITLE_DUPLICATE", "TEST_TITLE_REPEATS" ],
    // Rule 'Checker Mapping' of the testing canon.
    "test-hook": [ "TEST_HOOK" ],
    // Rule 'Checker Mapping' of the testing canon.
    "test-mock-global": [ "TEST_MOCK_GLOBAL" ],
    // Rule 'Checker Mapping' of the testing canon.
    "test-comment": [ "TEST_NO_UNIT_COMMENT", "TEST_NO_TEST_COMMENT" ],
    // Rule 'Checker Mapping' of the testing canon.
    "assert-message": [ "TEST_ASSERT_NO_MESSAGE" ],
    // Rule 'Checker Mapping' of the testing canon.
    "throws-validator": [ "TEST_THROWS_VALIDATOR" ],
  }).map(([ name, ids ]) => [ name, Object.freeze(ids) ])));

  // Name of the check of each finding id.
  // opt: built once from the check names -- valid because the check names are frozen
  static CHECK_BY_ID = Object.freeze(Object.fromEntries(Object.entries(Messages.CHECKS)
    .flatMap(([ name, ids ]) => ids.map((findingId) => [ findingId, name ]))));

  // Every id of the catalog under its own name, for a rule to name a finding without spelling a string.
  static IDS = Object.freeze(Object.fromEntries(Object.keys(Messages.TEMPLATES).map((key) => [ key, key ])));

  // Pattern of a placeholder inside a template, capturing its name.
  static PLACEHOLDER_RE = /\$\{(\w+)\}/g;


  /**
   * Build the text of a finding.
   *
   * @param {string} findingId - Id of the finding in the catalog.
   * @param {Record<string, string | number>} [params] - Value of each placeholder of the template, by its name.
   * @returns {string} The template with every placeholder replaced by its value.
   * @throws {RangeError} If the catalog holds no such id, or a placeholder of the template has no value.
   */
  static format(findingId, params = {}) {
    // guard: an id the catalog does not hold names no finding
    if (!Object.hasOwn(Messages.TEMPLATES, findingId)) {
      throw new RangeError(`unknown message id '${findingId}'`);
    }
    /** @type {Readonly<Record<string, string>>} */
    const templates = Messages.TEMPLATES;
    return templates[findingId].replace(Messages.PLACEHOLDER_RE, (_whole, key) => {
      // guard: a placeholder left without a value would print a broken finding
      if (!Object.hasOwn(params, key)) {
        throw new RangeError(`message '${findingId}' has no value for placeholder '${key}'`);
      }
      return String(params[key]);
    });
  }
}


module.exports.Messages = Messages;
