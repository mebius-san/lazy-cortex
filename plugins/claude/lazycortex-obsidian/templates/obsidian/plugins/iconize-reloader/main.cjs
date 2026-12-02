"use strict";

// waiver: Obsidian's plugin loader evaluates the bundle as CommonJS and hands it the app's API through `require`
const { Platform, Plugin, PluginSettingTab, Setting } = require("obsidian");

/**
 * @import { FSWatcher, Stats } from "node:fs"
 * @import { App, DataAdapter, EventRef, TAbstractFile, TFile, ToggleComponent, TextComponent } from "obsidian"
 */


// Plugin id of Iconize, whose data the reloader keeps in step with note frontmatter.
const TARGET_PLUGIN_ID = "obsidian-icon-folder";

// Plugin id of Folder Notes, whose template names a folder's note.
const FOLDER_NOTES_PLUGIN_ID = "folder-notes";

// Plugin id of Notebook Navigator, whose frontmatter settings the reloader aligns.
const NB_PLUGIN_ID = "notebook-navigator";

// View type of the file explorer.
const FILE_EXPLORER_ID = "file-explorer";

// Delay that coalesces a burst of writes into one repaint.
const DEBOUNCE_MS = 250;

// Delay that coalesces the events one disk write of a note raises.
const MD_WATCH_DEBOUNCE_MS = 80;

// Delay before the reloader checks that a folder entry it wrote survived concurrent writers.
const WATCHDOG_DELAY_MS = 500;

// Delay between the layout becoming ready and the first scan of the vault.
const INITIAL_SCAN_DELAY_MS = 100;

// Top-level vault directories whose notes never paint a folder.
const MD_WATCH_EXCLUDED = Object.freeze(new Set([ ".obsidian", ".git", ".claude", ".githooks", "node_modules" ]));

// Folder Notes template used when its settings name none.
const FOLDER_NOTE_TEMPLATE_DEFAULT = "{{folder_name}}";

// Placeholder of a Folder Notes template that stands for the folder's name.
const FOLDER_NAME_TOKEN = /\{\{\s*folder_name\s*\}\}/gu;

// Vault-relative directory that holds one directory per community plugin.
const PLUGINS_VAULT_DIR = ".obsidian/plugins";

// Name of a plugin's data file inside its directory.
const DATA_FILE_NAME = "data.json";

// Vault-relative data file of Iconize.
const DATA_VAULT_PATH = `${PLUGINS_VAULT_DIR}/${TARGET_PLUGIN_ID}/${DATA_FILE_NAME}`;

// Vault-relative data file of Folder Notes.
const FN_DATA_VAULT_PATH = `${PLUGINS_VAULT_DIR}/${FOLDER_NOTES_PLUGIN_ID}/${DATA_FILE_NAME}`;

// Vault-relative data file of Notebook Navigator.
const NB_DATA_VAULT_PATH = `${PLUGINS_VAULT_DIR}/${NB_PLUGIN_ID}/${DATA_FILE_NAME}`;

// Keys of Iconize's data file that hold its own blocks rather than icon entries.
const RESERVED_KEYS = Object.freeze(new Set([ "settings", "rules", "recentlyUsedIcons" ]));

// Extension of a note.
const NOTE_EXTENSION = ".md";

// Suffix of the scratch file an atomic note rewrite renames from.
const NOTE_SCRATCH_SUFFIX = ".md.tmp";

// Fence that opens and closes a note's frontmatter.
const FRONTMATTER_FENCE = "---";

// One line of frontmatter: a key and its raw value.
const FRONTMATTER_LINE = /^(?<key>[A-Za-z_][A-Za-z0-9_-]*):\s*(?<value>.*)$/u;

// Metadata-cache event of a note whose frontmatter was parsed again.
const CHANGED_EVENT = "changed";

// Vault event of a created file.
const CREATE_EVENT = "create";

// Vault event of a renamed file.
const RENAME_EVENT = "rename";

// Vault event of a deleted file.
const DELETE_EVENT = "delete";

// Settings the reloader starts from before its saved data applies.
const DEFAULT_SETTINGS = Object.freeze({
  iconFieldName: "iconize_icon",
  colorFieldName: "iconize_color",
  folderNotePropagation: true,
  enforceIconizeSettings: true,
});

// Prefix of every line the reloader logs.
const LOG_PREFIX = "[iconize-reloader]";

/**
 * Settings that name a frontmatter key.
 */
const FieldNameProp = Object.freeze({
  // The key that names an icon.
  ICON: "iconFieldName",
  // The key that names an icon's colour.
  COLOR: "colorFieldName",
});

/**
 * One member of `FieldNameProp`.
 *
 * @typedef {typeof FieldNameProp[keyof typeof FieldNameProp]} FieldNameProp
 */

/**
 * Settings the reloader keeps in its own data file.
 *
 * @typedef {object} ReloaderSettings
 * @property {string} iconFieldName - Frontmatter key that names an icon.
 * @property {string} colorFieldName - Frontmatter key that names an icon's colour.
 * @property {boolean} folderNotePropagation - Whether a folder note paints its folder.
 * @property {boolean} enforceIconizeSettings - Whether Iconize and Notebook Navigator are kept on the same keys.
 */

/**
 * An icon entry of Iconize's data file.
 *
 * @typedef {object} IconEntry
 * @property {string} iconName - Name of the icon.
 * @property {string} [iconColor] - Colour of the icon.
 */

/**
 * The icon and colour a note's frontmatter names.
 *
 * @typedef {object} IconFields
 * @property {string | null} icon - Icon name, or null when the frontmatter names no icon.
 * @property {string | null} color - Icon colour, or null when the frontmatter names no colour.
 */

/**
 * A parsed JSON object whose shape another plugin owns.
 *
 * @typedef {Record<string, unknown>} JsonRecord
 */

/**
 * The Node modules the desktop app provides to a plugin.
 *
 * @typedef {object} NodeModules
 * @property {typeof import("node:fs")} fileSystem - File-system module.
 * @property {typeof import("node:path")} path - Path module.
 */


/**
 * Tell whether a value is a non-null object whose keys can be read.
 *
 * @param {unknown} value - Value to test.
 * @returns {value is JsonRecord} Whether the value is such an object.
 */
function isRecord(value) {
  return typeof value === "object" && value !== null;
}


/**
 * Tell whether a vault entry is a file rather than a folder.
 *
 * @param {TAbstractFile} entry - Vault entry.
 * @returns {entry is TFile} Whether the entry is a file.
 */
function isFile(entry) {
  return !("children" in entry);
}


/**
 * Log a line of the reloader's activity.
 *
 * @param {...unknown} parts - Parts of the line.
 */
function logInfo(...parts) {
  // waiver: jscf-external-callers-may-inline-literals -- the parts are the wording of one log line

  // every line carries the reloader's prefix
  console.log(LOG_PREFIX, ...parts);
}


/**
 * Run a step that an event or a timer starts and cannot wait for, logging its failure.
 *
 * Notes:
 *   - A failure of the step is written to the console and never reaches the caller.
 *
 * @param {string} failure - Log line written when the step fails.
 * @param {() => Promise<unknown>} stepAsync - Step to run.
 */
async function runDetachedAsync(failure, stepAsync) {
  // waiver: jscf-external-callers-may-inline-literals -- the failure is the wording of one log line

  // nobody awaits the step, so its failure ends in the log
  try {
    await stepAsync();
  }
  // whatever failed, the caller is an event or a timer that has nobody to report to
  catch (error) {
    console.error(failure, error);
  }
}


/**
 * Read the status of a file.
 *
 * Notes:
 *   - Reads the disk synchronously.
 *
 * @param {NodeModules["fileSystem"]} fileSystem - File-system module.
 * @param {string} absPath - Absolute path.
 * @returns {Stats | null} The status, or null when the file is absent or unreadable.
 */
function statOrNull(fileSystem, absPath) {
  try {
    // the file's current status
    return fileSystem.statSync(absPath);
  }
  // an absent file has no status
  catch {
    return null;
  }
}


/**
 * Read a text file.
 *
 * Notes:
 *   - Reads the disk synchronously.
 *
 * @param {NodeModules["fileSystem"]} fileSystem - File-system module.
 * @param {string} absPath - Absolute path.
 * @returns {string | null} The text, or null when the file is absent or unreadable.
 */
function readTextOrNull(fileSystem, absPath) {
  try {
    // the file's whole text
    return fileSystem.readFileSync(absPath, "utf8");
  }
  // an absent or unreadable file has no text
  catch {
    return null;
  }
}


/**
 * Find the folder a note is the folder note of.
 *
 * @param {string | null} template - Folder Notes template, or null when the plugin is absent.
 * @param {string} vaultRelPath - Vault-relative path of the note.
 * @returns {string | null} Vault-relative path of the folder, or null when the note is no folder note.
 */
function findFolderNoteTarget(template, vaultRelPath) {
  // guard: without a template no note is a folder note
  if (template === null || template === "") {
    return null;
  }

  // guard: a note at the vault root has no parent folder
  const lastSlash = vaultRelPath.lastIndexOf("/");
  if (lastSlash < 0) {
    return null;
  }

  // guard: only a markdown note can be a folder note
  const parent = vaultRelPath.slice(0, lastSlash);
  const file = vaultRelPath.slice(lastSlash + 1);
  if (!file.endsWith(NOTE_EXTENSION)) {
    return null;
  }

  // Domain(obsidian.icon-repaint):
  // # Folder note
  // A note is the folder note of the folder it sits in when its name, without the extension, equals the
  // Folder Notes template once the folder-name placeholder in it is replaced by that folder's own name.
  // A template without the placeholder names one fixed note in every folder.

  // the note's stem must equal the template filled with the folder's name, taken literally even when it holds `$`
  const stem = file.slice(0, -NOTE_EXTENSION.length);
  const folderName = parent.split("/").pop() ?? "";
  const expected = template.replace(FOLDER_NAME_TOKEN, () => folderName);
  return stem === expected ? parent : null;
}


/**
 * Read the icon and colour a note's frontmatter names, straight from the disk.
 *
 * Serves a note the metadata cache has not parsed yet.
 *
 * Notes:
 *   - Reads the disk synchronously.
 *
 * @param {NodeModules["fileSystem"]} fileSystem - File-system module.
 * @param {string} absPath - Absolute path of the note.
 * @param {object} [options]
 * @param {string} [options.iconFieldName] - Frontmatter key that names the icon.
 * @param {string} [options.colorFieldName] - Frontmatter key that names the colour.
 * @returns {IconFields} The icon and colour, each null when absent.
 */
function readIconFieldsFromDisk(fileSystem,
                                absPath,
                                { iconFieldName = DEFAULT_SETTINGS.iconFieldName,
                                  colorFieldName = DEFAULT_SETTINGS.colorFieldName } = {}) {
  // guard: a note that vanished between the event and the read names nothing
  /** @type {IconFields} */
  const fields = { icon: null, color: null };
  const text = readTextOrNull(fileSystem, absPath);
  if (text === null) {
    return fields;
  }

  // a note saved with Windows line endings reads like any other
  const raw = text.replaceAll("\r\n", "\n");

  // guard: a note without a frontmatter block names nothing
  const opening = `${FRONTMATTER_FENCE}\n`;
  const end = raw.indexOf(`\n${FRONTMATTER_FENCE}`, opening.length);
  if (!raw.startsWith(opening) || end < 0) {
    return fields;
  }

  // each `key: value` line of the block is read, a quoted value without its quotes
  for (const line of raw.slice(opening.length, end).split("\n")) {
    // guard: a line that is no `key: value` pair is skipped
    const match = FRONTMATTER_LINE.exec(line);
    if (match?.groups === undefined) {
      continue;
    }

    // a value in matching quotes is read without them, and an empty value names nothing
    const key = match.groups.key;
    let value = (match.groups.value ?? "").trim();
    const isDoubleQuoted = value.startsWith("\"") && value.endsWith("\"");
    if (isDoubleQuoted || (value.startsWith("'") && value.endsWith("'"))) {
      value = value.slice(1, -1);
    }
    if (key === iconFieldName) {
      fields.icon = value === "" ? null : value;
    }
    else if (key === colorFieldName) {
      fields.color = value === "" ? null : value;
    }
  }
  return fields;
}



// ----------------------------------------------------------------------------------------
/**
 * Reader and writer of the data files of Iconize, Folder Notes and Notebook Navigator.
 *
 * Hands the reloader the other plugins' data as plain objects. A file that is absent, unreadable or holds no
 * JSON object reads as no data.
 *
 * Responsibilities:
 *   - Read and rewrite the data files on the vault's disk.
 */
class PluginDataFiles
{
  /**
   * Vault adapter the files are read and written through.
   *
   * @type {DataAdapter}
   */
  #adapter;


  /**
   * Bind the data files to the vault they live in.
   *
   * @param {DataAdapter} adapter - Vault adapter the files are read and written through.
   */
  constructor(adapter) {
    this.#adapter = adapter;
  }


  /**
   * Read a JSON data file.
   *
   * @param {string} vaultPath - Vault-relative path.
   * @returns {Promise<unknown>} Parsed content.
   * @throws {SyntaxError} If the file holds no valid JSON.
   * @throws {Error} If the file cannot be read.
   */
  async #readJsonAsync(vaultPath) {
    return JSON.parse(await this.#adapter.read(vaultPath));
  }


  /**
   * Write a JSON data file.
   *
   * Notes:
   *   - Replaces the file on disk.
   *
   * @param {string} vaultPath - Vault-relative path.
   * @param {JsonRecord} data - Content.
   * @throws {Error} If the file cannot be written.
   */
  async #writeJsonAsync(vaultPath, data) {
    await this.#adapter.write(vaultPath, `${JSON.stringify(data, null, 2)}\n`);
  }


  /**
   * Read a JSON data file that holds an object.
   *
   * @param {string} vaultPath - Vault-relative path.
   * @returns {Promise<JsonRecord | null>} Content, or null when absent, unreadable or not an object.
   */
  async #readRecordAsync(vaultPath) {
    try {
      // the file holds the plugin's object or nothing usable
      const data = await this.#readJsonAsync(vaultPath);
      return isRecord(data) ? data : null;
    }
    // an absent or malformed file reads as no data
    catch {
      return null;
    }
  }


  /**
   * Read Iconize's data.
   *
   * @returns {Promise<JsonRecord | null>} Data, or null when absent or unreadable.
   */
  readIconizeDataAsync() {
    return this.#readRecordAsync(DATA_VAULT_PATH);
  }


  /**
   * Write Iconize's data.
   *
   * Notes:
   *   - Replaces Iconize's data file on disk; the data the loaded Iconize plugin holds in memory is not touched.
   *
   * @param {JsonRecord} data - Data.
   * @throws {Error} If the file cannot be written.
   */
  async writeIconizeDataAsync(data) {
    await this.#writeJsonAsync(DATA_VAULT_PATH, data);
  }


  /**
   * Read Notebook Navigator's data.
   *
   * @returns {Promise<JsonRecord | null>} Data, or null when the plugin is absent or its data unreadable.
   */
  readNavigatorDataAsync() {
    return this.#readRecordAsync(NB_DATA_VAULT_PATH);
  }


  /**
   * Write Notebook Navigator's data.
   *
   * Notes:
   *   - Replaces Notebook Navigator's data file on disk.
   *
   * @param {JsonRecord} data - Data.
   * @throws {Error} If the file cannot be written.
   */
  async writeNavigatorDataAsync(data) {
    await this.#writeJsonAsync(NB_DATA_VAULT_PATH, data);
  }


  /**
   * Set a folder's icon entry in Iconize's data.
   *
   * Notes:
   *   - Rewrites Iconize's data file only when the entry changes; a path that names one of Iconize's own blocks
   *     is never written.
   *
   * @param {string} folderPath - Vault-relative path of the folder.
   * @param {string} iconName - Icon name.
   * @param {string | null} iconColor - Icon colour, or null when the icon keeps no colour of its own.
   * @returns {Promise<boolean>} Whether the data was written.
   * @throws {Error} If Iconize's data file cannot be written.
   */
  async upsertFolderEntryAsync(folderPath, iconName, iconColor) {
    // guard: no data to update, or a key that holds Iconize's own block
    const data = await this.readIconizeDataAsync();
    if (data === null || RESERVED_KEYS.has(folderPath)) {
      return false;
    }

    // guard: an entry that already says the same is left alone
    /** @type {IconEntry} */
    const entry = { iconName };
    if (iconColor !== null && iconColor !== "") {
      entry.iconColor = iconColor;
    }
    const existing = data[folderPath];
    if (isRecord(existing) && existing.iconName === entry.iconName && existing.iconColor === entry.iconColor) {
      return false;
    }

    // the entry replaces whatever the folder held
    data[folderPath] = entry;
    await this.writeIconizeDataAsync(data);
    return true;
  }


  /**
   * Remove a folder's icon entry from Iconize's data.
   *
   * Notes:
   *   - Rewrites Iconize's data file only when the folder has an entry; a path that names one of Iconize's own
   *     blocks is never written.
   *
   * @param {string} folderPath - Vault-relative path of the folder.
   * @returns {Promise<boolean>} Whether the data was written.
   * @throws {Error} If Iconize's data file cannot be written.
   */
  async removeFolderEntryAsync(folderPath) {
    // guard: no data, a key that holds Iconize's own block, or no entry to remove
    const data = await this.readIconizeDataAsync();
    if (data === null || RESERVED_KEYS.has(folderPath) || !(folderPath in data)) {
      return false;
    }

    // the folder loses its entry
    delete data[folderPath];
    await this.writeIconizeDataAsync(data);
    return true;
  }


  /**
   * Read the template that names a folder's note in Folder Notes.
   *
   * @returns {Promise<string | null>} Template, the plugin's default when its settings name none, or null when
   *   Folder Notes is absent or its data unreadable.
   */
  async readFolderNoteTemplateAsync() {
    try {
      // guard: a null document reads as no plugin
      const data = await this.#readJsonAsync(FN_DATA_VAULT_PATH);
      if (data === null) {
        return null;
      }

      // the plugin's template, or its default when it names none
      const name = isRecord(data) ? data.folderNoteName : null;
      return typeof name === "string" && name !== "" ? name : FOLDER_NOTE_TEMPLATE_DEFAULT;
    }
    // an absent or malformed file means Folder Notes is not installed
    catch {
      return null;
    }
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Keeper of the Folder Notes classes on a new folder and its note in the file explorer.
 *
 * Covers the short window after a folder note is created, while Folder Notes has not seen the note yet and may
 * strip the classes it puts on the folder and the note.
 *
 * Responsibilities:
 *   - Put a stripped class back on the folder's or the note's row in the file explorer.
 *   - End on its own, releasing every listener and timer it started in the app.
 *
 * Notes:
 *   - One keeper serves one folder note once; a new folder note gets a new keeper.
 */
class FolderNoteClassKeeper
{
  // Most attempts at finding both elements in the file explorer.
  static FIND_MAX = 30;

  // Delay between two attempts at finding the elements.
  static FIND_DELAY_MS = 200;

  // Longest time the classes are kept on.
  static OBSERVE_HARD_CAP_MS = 6000;

  // Time without a strip after which the classes count as settled.
  static OBSERVE_STABLE_MS = 1500;

  // Class Folder Notes puts on a folder that has a note.
  static FOLDER_CLASS = "has-folder-note";

  // Class Folder Notes puts on a folder's note.
  static FILE_CLASS = "is-folder-note";

  // Attribute of the class list the observers watch.
  static CLASS_ATTRIBUTE = "class";

  /**
   * Application whose metadata cache ends the keeping.
   *
   * @type {App}
   */
  #app;

  /**
   * Vault-relative path of the folder.
   *
   * @type {string}
   */
  #folderPath;

  /**
   * Vault-relative path of the folder's note.
   *
   * @type {string}
   */
  #filePath;

  // Moment the keeping started, in epoch milliseconds.
  #startedAt = 0;

  /**
   * Element of the folder in the file explorer, once found.
   *
   * @type {Element | null}
   */
  #folderEl = null;

  /**
   * Element of the note in the file explorer, once found.
   *
   * @type {Element | null}
   */
  #fileEl = null;

  /**
   * Observer that puts the folder's class back, once the elements are found.
   *
   * @type {MutationObserver | null}
   */
  #folderObs = null;

  /**
   * Observer that puts the note's class back, once the elements are found.
   *
   * @type {MutationObserver | null}
   */
  #fileObs = null;

  /**
   * Timer that ends the keeping once the classes settle.
   *
   * @type {ReturnType<typeof setTimeout> | null}
   */
  #stableTimer = null;

  /**
   * Timer that ends the keeping at the latest.
   *
   * @type {ReturnType<typeof setTimeout> | null}
   */
  #hardCapTimer = null;

  /**
   * Listener on the metadata cache that ends the keeping.
   *
   * @type {EventRef | null}
   */
  #metaRef = null;

  // Whether the keeping has ended.
  #isDone = false;

  // Number of attempts made at finding the elements.
  #attempts = 0;


  /**
   * Create a keeper for one folder and its note, idle until it is started.
   *
   * @param {App} app - Application whose file explorer shows the folder and whose metadata cache ends the keeping.
   * @param {string} folderPath - Vault-relative path of the folder.
   * @param {string} filePath - Vault-relative path of the folder's note.
   */
  constructor(app, folderPath, filePath) {
    this.#app = app;
    this.#folderPath = folderPath;
    this.#filePath = filePath;
  }


  /**
   * End the keeping and release everything it started in the app.
   *
   * Notes:
   *   - A second call does nothing.
   */
  #cleanup() {
    // guard: the keeping ends once
    if (this.#isDone) {
      return;
    }

    // everything the keeping started stops
    this.#isDone = true;
    this.#folderObs?.disconnect();
    this.#fileObs?.disconnect();
    if (this.#stableTimer !== null) {
      clearTimeout(this.#stableTimer);
    }
    if (this.#hardCapTimer !== null) {
      clearTimeout(this.#hardCapTimer);
    }
    if (this.#metaRef !== null) {
      this.#app.metadataCache.offref(this.#metaRef);
    }
  }


  /**
   * Restart the wait after which the classes count as settled.
   */
  #armStable() {
    // every new strip pushes the end of the keeping further out
    if (this.#stableTimer !== null) {
      clearTimeout(this.#stableTimer);
    }
    this.#stableTimer = setTimeout(() => {
      this.#cleanup();
    }, FolderNoteClassKeeper.OBSERVE_STABLE_MS);
  }


  /**
   * Put the folder's class back when it is missing.
   */
  #ensureFolder() {
    // a stripped class comes back and restarts the settle wait
    if (this.#folderEl !== null && !this.#folderEl.classList.contains(FolderNoteClassKeeper.FOLDER_CLASS)) {
      this.#folderEl.classList.add(FolderNoteClassKeeper.FOLDER_CLASS);
      this.#armStable();
    }
  }


  /**
   * Put the note's class back when it is missing.
   */
  #ensureFile() {
    // a stripped class comes back and restarts the settle wait
    if (this.#fileEl !== null && !this.#fileEl.classList.contains(FolderNoteClassKeeper.FILE_CLASS)) {
      this.#fileEl.classList.add(FolderNoteClassKeeper.FILE_CLASS);
      this.#armStable();
    }
  }


  /**
   * Start keeping the classes on the elements just found.
   *
   * Notes:
   *   - Registers observers on both elements, two timers and a metadata-cache listener, all released when the
   *     keeping ends.
   *
   * @param {Element} folderEl - Element of the folder.
   * @param {Element} fileEl - Element of the note.
   */
  #keep(folderEl, fileEl) {
    // the classes go on now
    this.#ensureFolder();
    this.#ensureFile();

    // a strip of either class is undone at once
    const observed = { attributes: true, attributeFilter: [ FolderNoteClassKeeper.CLASS_ATTRIBUTE ] };
    this.#folderObs = new globalThis.MutationObserver(() => {
      this.#ensureFolder();
    });
    this.#folderObs.observe(folderEl, observed);
    this.#fileObs = new globalThis.MutationObserver(() => {
      this.#ensureFile();
    });
    this.#fileObs.observe(fileEl, observed);

    // the keeping ends once the classes settle, or at the latest by the hard cap
    this.#armStable();
    const remaining = Math.max(0, FolderNoteClassKeeper.OBSERVE_HARD_CAP_MS - (Date.now() - this.#startedAt));
    this.#hardCapTimer = setTimeout(() => {
      this.#cleanup();
    }, remaining);

    // the Folder Notes plugin catches up once the metadata cache has seen the note
    this.#metaRef = this.#app.metadataCache.on(CHANGED_EVENT, (file) => {
      if (file.path === this.#filePath) {
        this.#cleanup();
      }
    });
  }


  /**
   * Look for both elements, and try again a little later while either is missing.
   *
   * Notes:
   *   - Gives up silently once the attempt limit is reached.
   */
  #find() {
    // guard: the keeping has ended
    if (this.#isDone) {
      return;
    }

    // the file explorer may not have rendered the new folder or note yet
    const folderEscaped = globalThis.CSS.escape(this.#folderPath);
    const fileEscaped = globalThis.CSS.escape(this.#filePath);
    this.#folderEl = globalThis.document.querySelector(`.nav-folder-title[data-path="${folderEscaped}"]`);
    this.#fileEl = globalThis.document.querySelector(`.nav-file-title[data-path="${fileEscaped}"]`);
    if (this.#folderEl !== null && this.#fileEl !== null) {
      this.#keep(this.#folderEl, this.#fileEl);
      return;
    }

    // the next attempt follows after a short delay, up to the attempt limit
    this.#attempts += 1;
    if (this.#attempts < FolderNoteClassKeeper.FIND_MAX) {
      setTimeout(() => {
        this.#find();
      }, FolderNoteClassKeeper.FIND_DELAY_MS);
    }
  }


  /**
   * Start keeping the classes on, from the first look for the elements.
   *
   * Notes:
   *   - Returns at once; the keeping runs on timers and DOM observers, and ends by itself within a hard time cap.
   *   - Call it once per keeper.
   */
  start() {
    // Domain(obsidian.icon-repaint):
    // # Folder note classes on a new folder
    // A new folder and its note are marked as folder and folder note in the file explorer as soon as both
    // appear there. Folder Notes may strip the marks while it still sees no note for the folder; the marks
    // are put back at once until the metadata cache has seen the note, until they stay untouched for a
    // short while, or until a hard time cap passes, whichever comes first.

    // the keeping runs from now
    this.#startedAt = Date.now();
    this.#find();
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Obsidian plugin that keeps Iconize's folder icons in step with folder-note frontmatter.
 *
 * Runs on desktop and on mobile; on desktop it also follows the disk, so a note written outside the app paints
 * its folder before the app parses it.
 *
 * Responsibilities:
 *   - Write and remove folder entries in Iconize's data as folder notes gain, change or lose an icon.
 *   - Repaint Iconize in place when Iconize's data changes, without reloading the window.
 *   - Keep Iconize and Notebook Navigator reading the same frontmatter keys as the reloader.
 */
class IconizeReloaderPlugin extends Plugin
{
  // Version of the bundle, equal to the version its manifest declares.
  static RELOADER_VERSION = "2.4.4";

  // Command that repaints Iconize on demand.
  static COMMAND_ID = "reload-iconize";

  // Name of the command in the command palette.
  static COMMAND_NAME = "Reload Iconize now";

  /**
   * Tag of the element that carries the plugin's stylesheet.
   *
   * @type {"style"}
   */
  static STYLE_TAG = "style";

  // Id of the style element that hides Iconize's second icon on aliased links.
  static ALIAS_STYLE_ID = "iconize-reloader-alias-icon-fix";

  /**
   * Stylesheet that hides Iconize's second icon on an aliased link.
   *
   * Iconize's live-preview link decorator hangs an icon widget on every internal-link syntax node. An aliased
   * wikilink is two such nodes, and Iconize resolves the alias text as its own link path, so the alias grows a
   * second, usually wrong, icon. The rule hides the alias-side widget, which sits directly before the alias
   * span, sometimes through CodeMirror's widget buffer. On a WebView without `:has()` the rule is inert.
   */
  static ALIAS_ICON_CSS = (
    ".iconize-icon-in-link:has(+ .cm-link-alias),\n"
    + ".iconize-icon-in-link:has(+ .cm-widgetBuffer + .cm-link-alias) { display: none; }"
  );

  // Selector of the icon Iconize paints inside a file-explorer row.
  static ICON_SELECTOR = ":scope > .iconize-icon";

  // Keys of a file-explorer item that may hold its row element, in the order they are tried.
  static TITLE_ELEMENT_KEYS = Object.freeze([ "selfEl", "titleEl", "el" ]);

  // Workspace event that makes Iconize and Folder Notes repaint.
  static LAYOUT_CHANGE_EVENT = "layout-change";

  /**
   * Settings of the reloader.
   *
   * Holds the defaults until loading reads the saved values over them; writable, and the settings tab saves
   * every change.
   *
   * @type {ReloaderSettings}
   */
  settings = { ...DEFAULT_SETTINGS };

  /**
   * Data files of the plugins the reloader works with, set on load.
   *
   * @type {PluginDataFiles | null}
   */
  #dataFiles = null;

  /**
   * Node modules of the desktop app, or null on mobile.
   *
   * @type {NodeModules | null}
   */
  #nodeModules = null;

  /**
   * Absolute vault path, or null on mobile.
   *
   * @type {string | null}
   */
  #basePath = null;

  /**
   * Absolute path of Iconize's data file, or null on mobile.
   *
   * @type {string | null}
   */
  #absDataFile = null;

  // Modification time of Iconize's data file last seen by the watcher.
  #lastMtime = 0;

  // Modification time of the reloader's own last write of Iconize's data file, zero once its echo passed.
  #lastSelfWriteMtime = 0;

  /**
   * Folder Notes template, or null when Folder Notes is absent.
   *
   * @type {string | null}
   */
  #folderNoteTemplate = null;

  /**
   * Timer of the pending repaint.
   *
   * @type {ReturnType<typeof setTimeout> | null}
   */
  #debounceTimer = null;

  /**
   * Timer of the pending re-read of Iconize's data after an outside change.
   *
   * Kept apart from the timer of the repaints after the reloader's own writes, so that one never replaces the
   * other.
   *
   * @type {ReturnType<typeof setTimeout> | null}
   */
  #reloadTimer = null;

  // Whether a repaint is running.
  #isRefreshing = false;

  /**
   * Watchers of the plugins' data directories and of the vault, desktop only.
   *
   * @type {FSWatcher[]}
   */
  #watchers = [];

  /**
   * Timers of the pending disk events, by vault-relative note path.
   *
   * @type {Map<string, ReturnType<typeof setTimeout>>}
   */
  #noteTimers = new Map();


  /**
   * Load the Node modules the desktop app provides.
   *
   * @returns {NodeModules | null} The modules, or null where the app provides none.
   */
  static #requireNodeModules() {
    try {
      // waiver: the Node modules exist on desktop only, so they are required where a failure can be caught,
      // under the bare names Obsidian's loader documents
      return { fileSystem: require("fs"), path: require("path") };
    }
    // the mobile app has no Node modules; the reloader then works from the metadata cache alone
    catch {
      return null;
    }
  }


  /**
   * Return the data files, which exist from the start of loading on.
   *
   * @returns {PluginDataFiles} The data files.
   * @throws {Error} If the plugin has not started loading.
   */
  #requireDataFiles() {
    // guard: the data files are created when loading starts
    if (this.#dataFiles === null) {
      throw new Error("expected the plugin to be loaded before its data files are used");
    }
    return this.#dataFiles;
  }


  /**
   * Find the Iconize plugin among the app's loaded plugins.
   *
   * @returns {JsonRecord | null} The plugin, or null when it is not loaded.
   */
  #findIconize() {
    // guard: an app without a plugin registry has no Iconize
    if (!("plugins" in this.app) || !isRecord(this.app.plugins) || !isRecord(this.app.plugins.plugins)) {
      return null;
    }

    // the registry holds loaded plugins by id
    const iconize = this.app.plugins.plugins[TARGET_PLUGIN_ID];
    return isRecord(iconize) ? iconize : null;
  }


  /**
   * Record the modification time of the reloader's own write of Iconize's data file.
   */
  #bumpSelfWriteMtime() {
    // guard: only the desktop watcher has an echo to suppress
    if (this.#absDataFile === null || this.#nodeModules === null) {
      return;
    }

    // the watcher skips the event of this time; a file gone right after the write leaves no echo
    const stats = statOrNull(this.#nodeModules.fileSystem, this.#absDataFile);
    if (stats !== null) {
      this.#lastSelfWriteMtime = stats.mtimeMs;
    }
  }


  /**
   * Read the icon and colour a note's cached frontmatter names.
   *
   * @param {TFile} file - Note.
   * @returns {IconFields} The icon and colour, each null when absent.
   */
  #extractIconFields(file) {
    // guard: a note without frontmatter names nothing
    const frontmatter = this.app.metadataCache.getFileCache(file)?.frontmatter;
    if (frontmatter === undefined) {
      return { icon: null, color: null };
    }

    // the configured keys name the icon and the colour
    const icon = frontmatter[this.settings.iconFieldName];
    const color = frontmatter[this.settings.colorFieldName];
    return {
      icon: typeof icon === "string" ? icon : null,
      color: typeof color === "string" ? color : null,
    };
  }


  /**
   * Mirror a folder entry into Iconize's in-memory data.
   *
   * Notes:
   *   - Changes the data the loaded Iconize plugin holds; nothing is written to disk.
   *
   * @param {string} folderPath - Vault-relative path of the folder.
   * @param {IconEntry | null} desired - Entry the folder now has, or null when it has none.
   */
  #mirrorFolderEntryToMemory(folderPath, desired) {
    // the Iconize plugin saves its in-memory data after every note save, so the entry written to disk goes there
    // too, and whichever writer runs second keeps it

    // guard: no Iconize data in memory, or a key that holds Iconize's own block
    const iconize = this.#findIconize();
    if (iconize === null || !isRecord(iconize.data) || RESERVED_KEYS.has(folderPath)) {
      return;
    }

    // a removal drops the entry, anything else replaces it
    if (desired === null) {
      delete iconize.data[folderPath];
    }
    else {
      iconize.data[folderPath] = { ...desired };
    }
  }


  /**
   * Record a write of Iconize's data and mirror it into memory.
   *
   * @param {string} target - Vault-relative path of the folder.
   * @param {IconEntry | null} desired - Entry the folder now has, or null when it has none.
   */
  #afterFolderWrite(target, desired) {
    // the watcher skips the echo, and Iconize's memory carries the same entry
    this.#bumpSelfWriteMtime();
    this.#mirrorFolderEntryToMemory(target, desired);
  }


  /**
   * Write a folder's entry again when a concurrent writer undid it.
   *
   * @param {string} target - Vault-relative path of the folder.
   * @param {IconEntry | null} desired - Entry the folder must have, or null when it must have none.
   * @throws {Error} If the plugin has not started loading, or Iconize's data file cannot be written.
   */
  async #verifyFolderEntryAsync(target, desired) {
    // guard: no data, or the entry already is what the reloader wrote
    const data = await this.#requireDataFiles().readIconizeDataAsync();
    if (data === null) {
      return;
    }
    const existing = data[target];
    const isAbsentAsDesired = desired === null && !(target in data);
    const isEqualAsDesired = desired !== null && isRecord(existing)
      && existing.iconName === desired.iconName && existing.iconColor === desired.iconColor;
    if (isAbsentAsDesired || isEqualAsDesired) {
      return;
    }

    // the entry is written once more and the explorer repaints
    logInfo("watchdog re-asserting", target, "→", desired);
    const wrote = desired === null
      ? await this.#requireDataFiles().removeFolderEntryAsync(target)
      : await this.#requireDataFiles().upsertFolderEntryAsync(target, desired.iconName, desired.iconColor ?? null);
    if (wrote) {
      this.#afterFolderWrite(target, desired);
      this.scheduleSelfRefresh();
    }
  }


  /**
   * Check a folder's entry again once concurrent writers settled.
   *
   * Notes:
   *   - Returns at once; the check runs after a delay and logs its own failure.
   *
   * @param {string} target - Vault-relative path of the folder.
   * @param {IconEntry | null} desired - Entry the folder must have, or null when it must have none.
   */
  #scheduleWatchdog(target, desired) {
    // the Iconize plugin writes its own stale data asynchronously after a note is deleted or saved, so the entry
    // is checked again once those writes settled; nobody waits for the check, which logs its own failure
    setTimeout(() => {
      runDetachedAsync("[iconize-reloader] watchdog failed", () => this.#verifyFolderEntryAsync(target, desired));
    }, WATCHDOG_DELAY_MS);
  }


  /**
   * Build the entry a folder gets from an icon and a colour.
   *
   * @param {string | null} icon - Icon name, or null for none.
   * @param {string | null} color - Icon colour, or null for none.
   * @returns {IconEntry | null} The entry, or null when no icon is named.
   */
  #makeDesiredEntry(icon, color) {
    // guard: without an icon the folder has no entry
    if (icon === null || icon === "") {
      return null;
    }
    return color !== null && color !== "" ? { iconName: icon, iconColor: color } : { iconName: icon };
  }


  /**
   * Write a folder's entry, or remove it when the folder gets none.
   *
   * Notes:
   *   - A write also reaches Iconize's memory, and the entry is checked again once concurrent writers settled.
   *
   * @param {string} target - Vault-relative path of the folder.
   * @param {IconEntry | null} desired - Entry the folder gets, or null when it gets none.
   * @returns {Promise<boolean>} Whether the data was written.
   * @throws {Error} If the plugin has not started loading, or Iconize's data file cannot be written.
   */
  async #writeFolderEntryAsync(target, desired) {
    // the entry is set or removed, and a write is mirrored and checked again once concurrent writers settled
    const wrote = desired === null
      ? await this.#requireDataFiles().removeFolderEntryAsync(target)
      : await this.#requireDataFiles().upsertFolderEntryAsync(target, desired.iconName, desired.iconColor ?? null);
    if (wrote) {
      this.#afterFolderWrite(target, desired);
      this.#scheduleWatchdog(target, desired);
    }
    return wrote;
  }


  /**
   * Apply a folder note's cached frontmatter to its folder's entry in Iconize's data.
   *
   * @param {TFile} file - Note.
   * @returns {Promise<boolean>} Whether the data was written.
   * @throws {Error} If the plugin has not started loading, or Iconize's data file cannot be written.
   */
  #applyFolderNoteAsync(file) {
    // guard: propagation is off, or the note is no folder note
    const target = this.settings.folderNotePropagation
      ? findFolderNoteTarget(this.#folderNoteTemplate, file.path)
      : null;
    if (target === null) {
      return Promise.resolve(false);
    }

    // the folder gets the icon the note names, or loses its entry when the note names none
    const { icon, color } = this.#extractIconFields(file);
    return this.#writeFolderEntryAsync(target, this.#makeDesiredEntry(icon, color));
  }


  /**
   * Remove the entry of the folder a deleted or renamed folder note belonged to.
   *
   * @param {string} oldPath - Vault-relative path the note had.
   * @returns {Promise<boolean>} Whether the data was written.
   * @throws {Error} If the plugin has not started loading, or Iconize's data file cannot be written.
   */
  #dropFolderNoteAsync(oldPath) {
    // guard: propagation is off, or the note was no folder note
    const target = this.settings.folderNotePropagation
      ? findFolderNoteTarget(this.#folderNoteTemplate, oldPath)
      : null;
    if (target === null) {
      return Promise.resolve(false);
    }

    // the folder loses its entry
    return this.#writeFolderEntryAsync(target, null);
  }


  /**
   * Find the row element of a file-explorer item.
   *
   * @param {unknown} item - File-explorer item.
   * @returns {Element | null} The row element, or null when the item has none.
   */
  #findTitleElement(item) {
    // guard: an item that is no object has no row
    if (!isRecord(item)) {
      return null;
    }

    // the first key that holds something names the row
    for (const key of IconizeReloaderPlugin.TITLE_ELEMENT_KEYS) {
      const candidate = item[key];
      if (candidate !== undefined && candidate !== null) {
        return candidate instanceof globalThis.Element ? candidate : null;
      }
    }
    return null;
  }


  /**
   * Remove the icons Iconize painted in the file explorer, so its next repaint paints every row again.
   *
   * @returns {number} Number of icons removed.
   */
  #stripExplorerIcons() {
    // every row of every file explorer loses its painted icon
    let stripped = 0;
    for (const leaf of this.app.workspace.getLeavesOfType(FILE_EXPLORER_ID)) {
      // guard: a view without file items has no rows
      const view = leaf.view;
      if (!("fileItems" in view) || !isRecord(view.fileItems)) {
        continue;
      }
      for (const item of Object.values(view.fileItems)) {
        // a row with a painted icon loses it
        const existing = this.#findTitleElement(item)?.querySelector(IconizeReloaderPlugin.ICON_SELECTOR);
        if (existing !== null && existing !== undefined) {
          existing.remove();
          stripped += 1;
        }
      }
    }
    return stripped;
  }


  /**
   * Replace Iconize's in-memory data with what its data file holds.
   *
   * Notes:
   *   - The object Iconize holds keeps its identity when both it and the file's content are objects, so every
   *     reference Iconize already keeps to it sees the new content.
   *
   * @param {JsonRecord} iconize - The Iconize plugin.
   */
  async #reloadIconizeDataAsync(iconize) {
    // guard: the Iconize plugin offers no way to read its data file
    if (typeof iconize.loadData !== "function") {
      return;
    }

    // the object Iconize holds keeps its identity and takes the file's content
    const fresh = await iconize.loadData();
    if (isRecord(fresh) && isRecord(iconize.data)) {
      for (const key of Object.keys(iconize.data)) {
        delete iconize.data[key];
      }
      Object.assign(iconize.data, fresh);
    }
    else {
      iconize.data = fresh;
    }
  }


  /**
   * Repaint Iconize in place, without disabling it or reloading the window.
   *
   * Notes:
   *   - A call made while a repaint runs does nothing.
   *   - A failure is written to the console and never reaches the caller.
   *
   * @param {object} [options]
   * @param {boolean} [options.reload] - Whether Iconize first re-reads its data file.
   */
  async #refreshTreeAsync({ reload = true } = {}) {
    // Domain(obsidian.icon-repaint):
    // # Repaint of Iconize in place
    // Iconize paints a file-explorer row only while the row holds nothing but its own parts, and it paints
    // a file explorer only once. A repaint therefore re-reads Iconize's data when it changed outside,
    // removes every icon already painted, lets Iconize forget the explorers it painted, and announces a
    // layout change, which Iconize and Folder Notes both answer by painting again. No plugin is switched
    // off and the window is not reloaded.

    // guard: one repaint at a time
    if (this.#isRefreshing) {
      return;
    }
    this.#isRefreshing = true;
    try {
      // guard: without Iconize there is nothing to repaint
      const iconize = this.#findIconize();
      if (iconize === null) {
        return;
      }

      // an outside change is read first; the reloader's own writes are already in Iconize's memory
      if (reload) {
        await this.#reloadIconizeDataAsync(iconize);
      }

      // the painted icons go, Iconize forgets its explorers, and the layout change makes everything repaint
      const stripped = this.#stripExplorerIcons();
      const explorers = iconize.registeredFileExplorers;
      if (isRecord(explorers) && typeof explorers.clear === "function") {
        explorers.clear();
      }
      this.app.workspace.trigger(IconizeReloaderPlugin.LAYOUT_CHANGE_EVENT);
      logInfo("refresh done; stripped", stripped, "existing icon nodes");
    }
    // a failed repaint leaves the explorer as it was, and the next change tries again
    catch (error) {
      console.error("[iconize-reloader] refresh failed", error);
    }
    // the next repaint may start
    finally {
      this.#isRefreshing = false;
    }
  }


  /**
   * Apply every folder note of the vault.
   *
   * Notes:
   *   - Every write of the scan is followed by a single repaint.
   *
   * @throws {Error} If the plugin has not started loading, or Iconize's data file cannot be written.
   */
  async #scanAsync() {
    // guard: without Folder Notes no note is a folder note
    if (this.#folderNoteTemplate === null) {
      return;
    }

    // the notes are applied one after another
    let wrote = false;
    for (const file of this.app.vault.getMarkdownFiles()) {
      // waiver: every write reads the data file the previous one wrote, so the notes must not overlap
      // eslint-disable-next-line no-await-in-loop
      wrote = await this.#applyFolderNoteAsync(file) || wrote;
    }

    // one repaint covers every write of the scan
    if (wrote) {
      this.scheduleSelfRefresh();
    }
  }


  /**
   * Repaint after a change of a note's cached frontmatter.
   *
   * @param {TFile} file - Note.
   * @throws {Error} If the plugin has not started loading, or Iconize's data file cannot be written.
   */
  async #onChangedFileAsync(file) {
    // guard: only a note can be a folder note
    if (!file.path.endsWith(NOTE_EXTENSION)) {
      return;
    }

    // a write is followed by a repaint
    if (await this.#applyFolderNoteAsync(file)) {
      this.scheduleSelfRefresh();
    }
  }


  /**
   * Repaint after a note was created, and keep the Folder Notes classes on a new folder note.
   *
   * @param {TAbstractFile} file - Created file.
   */
  #onCreate(file) {
    // guard: only a note can be a folder note, and only while Folder Notes is there
    if (!file.path.endsWith(NOTE_EXTENSION) || this.#folderNoteTemplate === null) {
      return;
    }

    // a new folder note repaints the explorer and gets its classes
    const target = findFolderNoteTarget(this.#folderNoteTemplate, file.path);
    if (target !== null) {
      this.scheduleSelfRefresh();
      new FolderNoteClassKeeper(this.app, target, file.path).start();
    }
  }


  /**
   * Move a folder's entry along with a renamed note.
   *
   * @param {TAbstractFile} file - Renamed file.
   * @param {string} oldPath - Vault-relative path the file had.
   * @throws {Error} If the plugin has not started loading, or Iconize's data file cannot be written.
   */
  async #onRenameAsync(file, oldPath) {
    // the old place loses its entry and the new place gets one
    let wrote = false;
    if (oldPath.endsWith(NOTE_EXTENSION)) {
      wrote = await this.#dropFolderNoteAsync(oldPath) || wrote;
    }
    if (file.path.endsWith(NOTE_EXTENSION) && isFile(file)) {
      wrote = await this.#applyFolderNoteAsync(file) || wrote;
    }

    // a write is followed by a repaint
    if (wrote) {
      this.scheduleSelfRefresh();
    }
  }


  /**
   * Remove a folder's entry along with its deleted note.
   *
   * @param {TAbstractFile} file - Deleted file.
   * @throws {Error} If the plugin has not started loading, or Iconize's data file cannot be written.
   */
  async #onDeleteAsync(file) {
    // guard: only a note can be a folder note
    if (!file.path.endsWith(NOTE_EXTENSION)) {
      return;
    }

    // a write is followed by a repaint
    if (await this.#dropFolderNoteAsync(file.path)) {
      this.scheduleSelfRefresh();
    }
  }


  /**
   * Re-align the other plugins' settings and repaint after Iconize's data file changed on disk.
   */
  async #onIconizeDataChangedAsync() {
    // an outside write can reset the frontmatter settings, so they are corrected before the repaint
    // limit: desktop only, the mobile app corrects them on load alone
    if (this.settings.enforceIconizeSettings) {
      await runDetachedAsync("[iconize-reloader] enforce on data.json change failed",
                             () => this.enforceIconizeSettingsAsync());
    }
    await this.#refreshTreeAsync();
  }


  /**
   * React to an event of the watcher on Iconize's plugin directory.
   *
   * @param {NodeModules} nodeModules - Node modules of the desktop app.
   * @param {string} absDataFile - Absolute path of Iconize's data file.
   */
  #onIconizeDirEvent(nodeModules, absDataFile) {
    // guard: a file gone between the event and the read, or a time unchanged since the last event
    const stats = statOrNull(nodeModules.fileSystem, absDataFile);
    if (stats === null || stats.mtimeMs === this.#lastMtime) {
      return;
    }
    this.#lastMtime = stats.mtimeMs;

    // guard: the reloader's own write is skipped once, and a later edit of the same time still repaints
    if (stats.mtimeMs === this.#lastSelfWriteMtime) {
      this.#lastSelfWriteMtime = 0;
      return;
    }

    // a burst of outside writes ends in one correction and re-read, which a repaint after the reloader's own
    // write never cancels; nobody waits for it, so it logs its own failure
    if (this.#reloadTimer !== null) {
      clearTimeout(this.#reloadTimer);
    }
    this.#reloadTimer = setTimeout(() => {
      this.#reloadTimer = null;
      runDetachedAsync("[iconize-reloader] refresh failed", () => this.#onIconizeDataChangedAsync());
    }, DEBOUNCE_MS);
  }


  /**
   * Re-read the Folder Notes template and apply every folder note again when it changed.
   *
   * @throws {Error} If the plugin has not started loading, or Iconize's data file cannot be written.
   */
  async #onFolderNotesDataChangedAsync() {
    // guard: the template is the same as before
    const next = await this.#requireDataFiles().readFolderNoteTemplateAsync();
    if (next === this.#folderNoteTemplate) {
      return;
    }

    // every folder note is applied under the new template
    this.#folderNoteTemplate = next;
    logInfo("folder-notes template changed →", next);
    await this.#scanAsync();
  }


  /**
   * Apply a folder note's frontmatter to its folder's entry, read straight from the disk.
   *
   * @param {NodeModules} nodeModules - Node modules of the desktop app.
   * @param {string} basePath - Absolute vault path.
   * @param {string} vaultRel - Vault-relative path of the note.
   * @throws {Error} If the plugin has not started loading, or Iconize's data file cannot be written.
   */
  async #applyFolderNoteFromDiskAsync(nodeModules, basePath, vaultRel) {
    // guard: propagation is off, or the note is no folder note
    const target = this.settings.folderNotePropagation
      ? findFolderNoteTarget(this.#folderNoteTemplate, vaultRel)
      : null;
    if (target === null) {
      return;
    }

    // a note still on disk names the folder's icon, a deleted one names none
    const absPath = nodeModules.path.join(basePath, vaultRel);
    const exists = statOrNull(nodeModules.fileSystem, absPath)?.isFile() ?? false;
    const fields = exists
      ? readIconFieldsFromDisk(nodeModules.fileSystem, absPath, {
        iconFieldName: this.settings.iconFieldName,
        colorFieldName: this.settings.colorFieldName,
      })
      : { icon: null, color: null };

    // guard: the folder already has what the note names
    const desired = this.#makeDesiredEntry(fields.icon, fields.color);
    if (!await this.#writeFolderEntryAsync(target, desired)) {
      return;
    }

    // a write is repainted and logged
    this.scheduleSelfRefresh();
    if (desired !== null) {
      logInfo("fs.watch upsert", target, "→", desired);
    }
    else if (exists) {
      logInfo("fs.watch remove", target, "(no icon in fm)");
    }
    else {
      logInfo("fs.watch remove", target, "(file deleted)");
    }
  }


  /**
   * React to an event of the watcher on the whole vault.
   *
   * @param {NodeModules} nodeModules - Node modules of the desktop app.
   * @param {string} basePath - Absolute vault path.
   * @param {string | null} filename - Path of the changed file, relative to the vault.
   */
  #onVaultEvent(nodeModules, basePath, filename) {
    // guard: an event without a file name names nothing
    if (filename === null) {
      return;
    }

    // guard: only a note outside the tool directories can be a folder note
    const vaultRel = filename.split(nodeModules.path.sep).join("/");
    const isNote = vaultRel.endsWith(NOTE_EXTENSION) && !vaultRel.endsWith(NOTE_SCRATCH_SUFFIX);
    if (!isNote || MD_WATCH_EXCLUDED.has(vaultRel.split("/", 1)[0] ?? "")) {
      return;
    }

    // guard: a cheap check of the name keeps every other note out
    if (this.#folderNoteTemplate === null || findFolderNoteTarget(this.#folderNoteTemplate, vaultRel) === null) {
      return;
    }

    // the events one write raises end in one apply; nobody waits for it, so it logs its own failure
    const prev = this.#noteTimers.get(vaultRel);
    if (prev !== undefined) {
      clearTimeout(prev);
    }
    this.#noteTimers.set(vaultRel, setTimeout(() => {
      this.#noteTimers.delete(vaultRel);
      runDetachedAsync("[iconize-reloader] applyFolderNoteFromDisk failed",
                       () => this.#applyFolderNoteFromDiskAsync(nodeModules, basePath, vaultRel));
    }, MD_WATCH_DEBOUNCE_MS));
  }


  /**
   * Open the desktop watchers that follow the plugins' data and the vault's notes on disk.
   *
   * Notes:
   *   - A watcher the platform refuses, on a plugin's absent directory or on the vault, is left out, and the
   *     others still open.
   *
   * @param {NodeModules} nodeModules - Node modules of the desktop app.
   * @param {string} basePath - Absolute vault path.
   * @param {string} absDataFile - Absolute path of Iconize's data file.
   */
  #openWatchers(nodeModules, basePath, absDataFile) {
    // the directory is watched rather than the file, which an atomic rename by a sync tool replaces
    const pluginsDir = nodeModules.path.join(basePath, PLUGINS_VAULT_DIR);
    const iconizeDir = nodeModules.path.join(pluginsDir, TARGET_PLUGIN_ID);
    try {
      this.#watchers.push(nodeModules.fileSystem.watch(iconizeDir, { persistent: false }, (_event, filename) => {
        if (filename === DATA_FILE_NAME) {
          this.#onIconizeDirEvent(nodeModules, absDataFile);
        }
      }));
    }
    // waiver: an absent directory is the expected state of a vault without Iconize and reports nothing
    // the Iconize directory is absent, so there is no data to follow until Iconize is installed and loaded
    catch {
      // nothing to watch
    }

    // a new Folder Notes template re-applies every folder note; nobody waits for it, so it logs its own failure
    const folderNotesDir = nodeModules.path.join(pluginsDir, FOLDER_NOTES_PLUGIN_ID);
    try {
      this.#watchers.push(nodeModules.fileSystem.watch(folderNotesDir, { persistent: false }, (_event, filename) => {
        if (filename === DATA_FILE_NAME) {
          runDetachedAsync("[iconize-reloader] fnWatcher handler failed",
                           () => this.#onFolderNotesDataChangedAsync());
        }
      }));
    }
    // waiver: an absent directory is the expected state of a vault without Folder Notes and reports nothing
    // the Folder Notes directory is absent, so the folder side stays inert while file-side painting still works
    catch {
      // nothing to watch
    }

    // a note written on disk paints its folder without waiting for the metadata cache, which can lag by seconds
    try {
      this.#watchers.push(nodeModules.fileSystem.watch(basePath, { persistent: false, recursive: true },
                                                       (_event, filename) => {
                                                         this.#onVaultEvent(nodeModules, basePath, filename);
                                                       }));
      logInfo("watching vault for folder-notes →", basePath);
    }
    // the platform refuses a recursive watch, and the metadata cache still drives the folder side
    catch (error) {
      console.warn("[iconize-reloader] vault fs.watch failed; folder-note disk events inert", error);
    }
    logInfo("watching", absDataFile);
  }


  /**
   * Close the desktop watchers and drop the pending timers.
   */
  #closeWatchers() {
    // every watcher and every pending timer goes with the plugin
    for (const watcher of this.#watchers) {
      watcher.close();
    }
    this.#watchers = [];
    if (this.#debounceTimer !== null) {
      clearTimeout(this.#debounceTimer);
    }
    if (this.#reloadTimer !== null) {
      clearTimeout(this.#reloadTimer);
    }
    for (const timer of this.#noteTimers.values()) {
      clearTimeout(timer);
    }
    this.#noteTimers.clear();
  }


  /**
   * Add the style element that hides Iconize's second icon on aliased links, removed again on unload.
   */
  #addAliasIconStyle() {
    // the element lives as long as the plugin
    const style = globalThis.document.createElement(IconizeReloaderPlugin.STYLE_TAG);
    style.id = IconizeReloaderPlugin.ALIAS_STYLE_ID;
    style.textContent = IconizeReloaderPlugin.ALIAS_ICON_CSS;
    globalThis.document.head.appendChild(style);
    this.register(() => {
      style.remove();
    });
  }


  /**
   * Resolve the desktop paths the watchers and the echo suppression need.
   */
  #resolveDesktopPaths() {
    // the mobile app has neither Node modules nor an absolute vault path
    this.#nodeModules = Platform.isMobile ? null : IconizeReloaderPlugin.#requireNodeModules();
    const adapter = this.app.vault.adapter;
    const basePath = "basePath" in adapter ? adapter.basePath : null;
    this.#basePath = !Platform.isMobile && typeof basePath === "string" && basePath !== "" ? basePath : null;
    if (!Platform.isMobile && this.#basePath === null) {
      console.warn("[iconize-reloader] desktop without basePath; fs.watch path inert");
    }

    // guard: the absolute paths exist on desktop only
    if (this.#nodeModules === null || this.#basePath === null) {
      return;
    }

    // the data file's current time is the baseline the watcher compares against
    this.#absDataFile = this.#nodeModules.path.join(this.#basePath, DATA_VAULT_PATH);
    this.#lastMtime = statOrNull(this.#nodeModules.fileSystem, this.#absDataFile)?.mtimeMs ?? 0;
  }


  /**
   * Listen to the vault and the metadata cache, which drive the folder side on every platform.
   */
  #registerVaultEvents() {
    // a parsed note's frontmatter applies to its folder; nobody waits for it, so it logs its own failure
    this.registerEvent(this.app.metadataCache.on(CHANGED_EVENT, (file) => {
      runDetachedAsync("[iconize-reloader] applyFolderNote failed", () => this.#onChangedFileAsync(file));
    }));

    // a created, renamed or deleted note moves its folder's entry, each handler logging its own failure
    this.registerEvent(this.app.vault.on(CREATE_EVENT, (file) => {
      this.#onCreate(file);
    }));
    this.registerEvent(this.app.vault.on(RENAME_EVENT, (file, oldPath) => {
      runDetachedAsync("[iconize-reloader] rename handler failed", () => this.#onRenameAsync(file, oldPath));
    }));
    this.registerEvent(this.app.vault.on(DELETE_EVENT, (file) => {
      runDetachedAsync("[iconize-reloader] delete handler failed", () => this.#onDeleteAsync(file));
    }));
  }


  /**
   * Bring the reloader into service when Obsidian enables it.
   *
   * From the end of loading on, folder notes paint their folders, a change of Iconize's data repaints Iconize, and
   * the repaint command and the settings tab are offered.
   *
   * Notes:
   *   - Registers vault and metadata-cache listeners and, on desktop, disk watchers; all of them end when the
   *     plugin unloads.
   *   - Rewrites Iconize's and Notebook Navigator's data files when enforcement is on and their settings differ.
   *   - Adds a style element to the document head, removed again on unload.
   *
   * @override
   */
  // waiver: the name is the lifecycle method Obsidian's loader calls
  async onload() {
    // the saved settings apply first, and the alias icon fix goes on at once
    await this.loadSettingsAsync();
    this.#addAliasIconStyle();
    this.#dataFiles = new PluginDataFiles(this.app.vault.adapter);
    this.#resolveDesktopPaths();

    // the other plugins read the same frontmatter keys as the reloader, each aligned on its own
    if (this.settings.enforceIconizeSettings) {
      await runDetachedAsync("[iconize-reloader] enforceIconizeSettings failed",
                             () => this.enforceIconizeSettingsAsync());
      await runDetachedAsync("[iconize-reloader] enforceNotebookNavigatorSettings failed",
                             () => this.enforceNavigatorSettingsAsync());
    }

    // the Folder Notes template decides which notes are folder notes
    this.#folderNoteTemplate = await this.#dataFiles.readFolderNoteTemplateAsync();
    if (this.#folderNoteTemplate === null) {
      console.warn("[iconize-reloader] folder-notes plugin not installed/disabled — folder-icon propagation inert");
    }

    // the vault events drive the folder side, and a scan applies every folder note once the layout is ready
    this.#registerVaultEvents();
    this.app.workspace.onLayoutReady(() => {
      setTimeout(() => {
        runDetachedAsync("[iconize-reloader] initialScan failed", () => this.rescanAsync());
      }, INITIAL_SCAN_DELAY_MS);
    });

    // the desktop watchers follow the disk, while the mobile app relies on the metadata cache alone
    if (this.#nodeModules !== null && this.#basePath !== null && this.#absDataFile !== null) {
      this.#openWatchers(this.#nodeModules, this.#basePath, this.#absDataFile);
    }
    else if (Platform.isMobile) {
      logInfo("mobile mode — metadataCache-only (fs.watch surface inert)");
    }
    this.register(() => {
      this.#closeWatchers();
    });

    // the repaint is offered as a command, the settings as a tab
    this.addCommand({
      id: IconizeReloaderPlugin.COMMAND_ID,
      name: IconizeReloaderPlugin.COMMAND_NAME,
      callback: () => this.#refreshTreeAsync(),
    });
    this.addSettingTab(new IconizeReloaderSettingTab(this.app, this));
  }


  /**
   * Read the reloader's saved settings over the defaults.
   */
  async loadSettingsAsync() {
    // saved values win over the defaults
    const stored = await this.loadData();
    this.settings = { ...DEFAULT_SETTINGS, ...isRecord(stored) ? stored : {} };
  }


  /**
   * Save the reloader's settings.
   */
  async saveSettingsAsync() {
    await this.saveData(this.settings);
  }


  /**
   * Schedule one repaint after the reloader's own writes, without re-reading Iconize's data file.
   *
   * Notes:
   *   - Returns at once; calls that follow each other within the debounce delay share one repaint, which logs
   *     its own failure.
   */
  scheduleSelfRefresh() {
    // Decision: repaint from Iconize's memory, not from its data file — the reloader's writes are already
    // mirrored there, and on mobile a read may land before Iconize's pending save and bring back an older colour

    // a burst of writes ends in one repaint, which logs its own failure
    if (this.#debounceTimer !== null) {
      clearTimeout(this.#debounceTimer);
    }
    this.#debounceTimer = setTimeout(() => {
      this.#debounceTimer = null;
      runDetachedAsync("[iconize-reloader] refresh failed", () => this.#refreshTreeAsync({ reload: false }));
    }, DEBOUNCE_MS);
  }


  /**
   * Apply every folder note of the vault under the current settings.
   *
   * Notes:
   *   - Rewrites Iconize's data file for every folder whose entry changes, and repaints once afterwards.
   *
   * @throws {Error} If the plugin has not started loading, or Iconize's data file cannot be written.
   */
  async rescanAsync() {
    await this.#scanAsync();
  }


  /**
   * Point Iconize's frontmatter feature at the reloader's field names and switch it on.
   *
   * Guarantees:
   *   - Iconize's data file is never created here: when it is missing nothing is written, so Iconize writes its
   *     own defaults first and the next change of the file corrects them.
   *
   * Notes:
   *   - A correction also reaches the settings the loaded Iconize plugin holds in memory, so its next save keeps
   *     it.
   *
   * @returns {Promise<boolean>} Whether Iconize's data file was written.
   * @throws {Error} If the plugin has not started loading, or Iconize's data file cannot be written.
   */
  async enforceIconizeSettingsAsync() {
    // Contract:
    // Iconize's data file is never created here: when it is missing nothing is written, so Iconize writes
    // its own defaults first and the next change of the file corrects them.

    // guard: no Iconize data file
    const data = await this.#requireDataFiles().readIconizeDataAsync();
    if (data === null) {
      return false;
    }

    // the three frontmatter settings are set where they differ
    const settings = isRecord(data.settings) ? data.settings : {};
    data.settings = settings;
    let changed = false;
    if (settings.iconInFrontmatterEnabled !== true) {
      settings.iconInFrontmatterEnabled = true;
      changed = true;
    }
    if (settings.iconInFrontmatterFieldName !== this.settings.iconFieldName) {
      settings.iconInFrontmatterFieldName = this.settings.iconFieldName;
      changed = true;
    }
    if (settings.iconColorInFrontmatterFieldName !== this.settings.colorFieldName) {
      settings.iconColorInFrontmatterFieldName = this.settings.colorFieldName;
      changed = true;
    }

    // guard: nothing differed
    if (!changed) {
      return false;
    }

    // the file and Iconize's memory both carry the correction, so Iconize's next save keeps it
    await this.#requireDataFiles().writeIconizeDataAsync(data);
    this.#bumpSelfWriteMtime();
    const iconize = this.#findIconize();
    if (iconize !== null && isRecord(iconize.data)) {
      const live = isRecord(iconize.data.settings) ? iconize.data.settings : {};
      iconize.data.settings = live;
      live.iconInFrontmatterEnabled = true;
      live.iconInFrontmatterFieldName = this.settings.iconFieldName;
      live.iconColorInFrontmatterFieldName = this.settings.colorFieldName;
    }
    logInfo("re-asserted Iconize frontmatter settings →", this.settings.iconFieldName, "/",
            this.settings.colorFieldName);
    return true;
  }


  /**
   * Point Notebook Navigator's frontmatter reading at the reloader's field names and switch it on.
   *
   * @returns {Promise<boolean>} Whether Notebook Navigator's data file was written.
   * @throws {Error} If the plugin has not started loading, or Notebook Navigator's data file cannot be written.
   */
  async enforceNavigatorSettingsAsync() {
    // guard: the Notebook Navigator plugin is not installed
    const data = await this.#requireDataFiles().readNavigatorDataAsync();
    if (data === null) {
      return false;
    }

    // the three frontmatter settings are set where they differ
    let changed = false;
    if (data.useFrontmatterMetadata !== true) {
      data.useFrontmatterMetadata = true;
      changed = true;
    }
    if (data.frontmatterIconField !== this.settings.iconFieldName) {
      data.frontmatterIconField = this.settings.iconFieldName;
      changed = true;
    }
    if (data.frontmatterColorField !== this.settings.colorFieldName) {
      data.frontmatterColorField = this.settings.colorFieldName;
      changed = true;
    }

    // a difference is written back
    if (changed) {
      await this.#requireDataFiles().writeNavigatorDataAsync(data);
      logInfo("re-asserted Notebook Navigator frontmatter settings →", this.settings.iconFieldName, "/",
              this.settings.colorFieldName);
    }
    return changed;
  }
}



// ----------------------------------------------------------------------------------------
/**
 * Settings tab of the reloader.
 *
 * Shows one row per setting and applies a change as soon as the user makes it.
 *
 * Responsibilities:
 *   - Save every change to the reloader's data file.
 *   - Push a new field name or a re-enabled enforcement into the other plugins and the folder entries at once.
 */
class IconizeReloaderSettingTab extends PluginSettingTab
{
  /**
   * Tag of the tab's heading element.
   *
   * @type {"h2"}
   */
  static HEADING_TAG = "h2";

  // Heading of the tab.
  static HEADING = "Iconize Reloader";

  // Name of the propagation toggle.
  static PROPAGATION_NAME = "Folder-note → folder icon propagation";

  // Description of the propagation toggle.
  static PROPAGATION_DESC = (
    "Watch every folder-note's frontmatter and write the matching icon entry into Iconize's data.json so the "
    + "parent folder paints with the configured icon. Turn off to leave folders alone (file-side painting via "
    + "Iconize's built-in frontmatter feature still works)."
  );

  // Name of the icon field.
  static ICON_FIELD_NAME = "Icon field name";

  // Name of the colour field.
  static COLOR_FIELD_NAME = "Color field name";

  // What a field-name text box says it configures, by setting.
  static FIELD_SUBJECTS = Object.freeze({ iconFieldName: "icon name", colorFieldName: "icon color" });

  // Name of the enforcement toggle.
  static ENFORCE_NAME = "Re-assert plugin settings on load";

  // Description of the enforcement toggle.
  static ENFORCE_DESC = (
    "On every reloader load (and, on desktop, whenever Iconize rewrites its data.json), push "
    + "iconInFrontmatterEnabled=true plus the field names above into Iconize's settings, and "
    + "useFrontmatterMetadata=true with the same field names into Notebook Navigator's settings (when present). "
    + "Survives manual toggling-off in either plugin's own settings UI."
  );

  /**
   * Plugin the tab configures.
   *
   * @type {IconizeReloaderPlugin}
   */
  #reloader;

  /**
   * Timers of the field names being typed, by setting; a name applies once its box stays unchanged for a moment.
   *
   * @type {Map<FieldNameProp, ReturnType<typeof setTimeout>>}
   */
  #fieldTimers = new Map();

  /**
   * The field-name change applied last, which the next one waits for.
   *
   * @type {Promise<void>}
   */
  #commitChain = Promise.resolve();


  /**
   * Attach the tab to the reloader whose settings it edits.
   *
   * @param {App} app - Application the tab is shown in.
   * @param {IconizeReloaderPlugin} plugin - Plugin the tab configures.
   */
  constructor(app, plugin) {
    // the base tab owns the container
    super(app, plugin);

    // the plugin's settings are what the tab edits
    this.#reloader = plugin;
  }


  /**
   * Describe a field-name text box.
   *
   * @param {FieldNameProp} key - Setting the box edits.
   * @returns {string} The description.
   */
  #describeField(key) {
    // the description names the default the box falls back to
    return (
      "Frontmatter key the reloader reads — and Iconize is configured to read — for the "
      + `${IconizeReloaderSettingTab.FIELD_SUBJECTS[key]}. Default: ${DEFAULT_SETTINGS[key]}`
    );
  }


  /**
   * Save a new field name and re-apply it everywhere.
   *
   * Notes:
   *   - A blank name falls back to the default; a failure of the re-apply is logged and never reaches the caller.
   *
   * @param {FieldNameProp} key - Setting the box edits.
   * @param {string} value - Text of the box.
   */
  async #saveFieldNameAsync(key, value) {
    // guard: a blank box means the default, and an unchanged name needs no work
    const next = value.trim() === "" ? DEFAULT_SETTINGS[key] : value.trim();
    if (next === this.#reloader.settings[key]) {
      return;
    }

    // the name is saved and pushed into the other plugins and the folders
    this.#reloader.settings[key] = next;
    await this.#reloader.saveSettingsAsync();
    await runDetachedAsync("[iconize-reloader] re-apply after field change failed",
                           () => this.#reapplyAfterFieldChangeAsync());
  }


  /**
   * Save the propagation toggle.
   *
   * @param {boolean} value - New state.
   */
  async #savePropagationAsync(value) {
    this.#reloader.settings.folderNotePropagation = value;
    await this.#reloader.saveSettingsAsync();
  }


  /**
   * Save the enforcement toggle, and align the other plugins at once when it is switched on.
   *
   * @param {boolean} value - New state.
   */
  async #saveEnforcementAsync(value) {
    // the state is saved first
    this.#reloader.settings.enforceIconizeSettings = value;
    await this.#reloader.saveSettingsAsync();

    // guard: switching off changes nothing in the other plugins
    if (!value) {
      return;
    }

    // each plugin is aligned on its own, a failure of one leaving the other to run
    await runDetachedAsync("[iconize-reloader] enforce iconize on toggle failed",
                           () => this.#reloader.enforceIconizeSettingsAsync());
    await runDetachedAsync("[iconize-reloader] enforce notebook-navigator on toggle failed",
                           () => this.#reloader.enforceNavigatorSettingsAsync());
  }


  /**
   * Push new field names into the other plugins and apply every folder note under them.
   *
   * @throws {Error} If a data file of Iconize or Notebook Navigator cannot be written.
   */
  async #reapplyAfterFieldChangeAsync() {
    // the other plugins read the new names, and every folder entry is rewritten under them
    if (this.#reloader.settings.enforceIconizeSettings) {
      await this.#reloader.enforceIconizeSettingsAsync();
      await this.#reloader.enforceNavigatorSettingsAsync();
    }
    await this.#reloader.rescanAsync();
    this.#reloader.scheduleSelfRefresh();
  }


  /**
   * Build the toggle of a boolean setting.
   *
   * @param {ToggleComponent} toggle - Toggle the row holds.
   * @param {boolean} value - Current state.
   * @param {(value: boolean) => Promise<void>} saveAsync - Saves a new state; its failure is logged.
   */
  #buildToggle(toggle, value, saveAsync) {
    // the app drops what the change handler returns, so the save logs its own failure
    toggle.setValue(value).onChange((next) => {
      runDetachedAsync("[iconize-reloader] saving a setting failed", () => saveAsync(next));
    });
  }


  /**
   * Build the text box of a field-name setting.
   *
   * @param {TextComponent} text - Text box the row holds.
   * @param {FieldNameProp} key - Setting the box edits.
   */
  #buildFieldText(text, key) {
    // every keystroke postpones the change until typing stops
    text.setPlaceholder(DEFAULT_SETTINGS[key]).setValue(this.#reloader.settings[key]).onChange((value) => {
      this.#scheduleFieldCommit(key, value);
    });
  }


  /**
   * Apply a typed field name once its box stays unchanged for a moment.
   *
   * @param {FieldNameProp} key - Setting the box edits.
   * @param {string} value - Text of the box.
   */
  #scheduleFieldCommit(key, value) {
    // Decision: apply a field name once typing stops, not per keystroke — a partial name would rewrite the other
    // plugins' settings and strip every folder icon the name no longer finds

    // the pending change of this box gives way to the newer text
    const pending = this.#fieldTimers.get(key);
    if (pending !== undefined) {
      clearTimeout(pending);
    }

    // the change runs after the one before it; nobody waits for it, and it logs its own failure
    this.#fieldTimers.set(key, setTimeout(() => {
      this.#fieldTimers.delete(key);
      this.#commitChain = this.#commitAfterAsync(this.#commitChain, key, value);
    }, DEBOUNCE_MS));
  }


  /**
   * Apply a field name once the change before it is done, so two never rewrite the data files at once.
   *
   * @param {Promise<void>} previous - The change applied before this one.
   * @param {FieldNameProp} key - Setting the box edits.
   * @param {string} value - Text of the box.
   */
  async #commitAfterAsync(previous, key, value) {
    // the previous change never fails, since it logs its own failure
    await previous;
    await runDetachedAsync("[iconize-reloader] saving a setting failed", () => this.#saveFieldNameAsync(key, value));
  }


  /**
   * Fill the tab with the reloader's settings.
   *
   * Notes:
   *   - Replaces whatever the tab showed before, so every opening shows the current values.
   *
   * @override
   */
  display() {
    // the tab is rebuilt from scratch each time it opens
    this.containerEl.empty();
    this.containerEl.createEl(IconizeReloaderSettingTab.HEADING_TAG, { text: IconizeReloaderSettingTab.HEADING });

    // one row per setting
    new Setting(this.containerEl)
      .setName(IconizeReloaderSettingTab.PROPAGATION_NAME)
      .setDesc(IconizeReloaderSettingTab.PROPAGATION_DESC)
      .addToggle((toggle) => {
        this.#buildToggle(toggle, this.#reloader.settings.folderNotePropagation,
                          (value) => this.#savePropagationAsync(value));
      });
    new Setting(this.containerEl)
      .setName(IconizeReloaderSettingTab.ICON_FIELD_NAME)
      .setDesc(this.#describeField(FieldNameProp.ICON))
      .addText((text) => {
        this.#buildFieldText(text, FieldNameProp.ICON);
      });
    new Setting(this.containerEl)
      .setName(IconizeReloaderSettingTab.COLOR_FIELD_NAME)
      .setDesc(this.#describeField(FieldNameProp.COLOR))
      .addText((text) => {
        this.#buildFieldText(text, FieldNameProp.COLOR);
      });
    new Setting(this.containerEl)
      .setName(IconizeReloaderSettingTab.ENFORCE_NAME)
      .setDesc(IconizeReloaderSettingTab.ENFORCE_DESC)
      .addToggle((toggle) => {
        this.#buildToggle(toggle, this.#reloader.settings.enforceIconizeSettings,
                          (value) => this.#saveEnforcementAsync(value));
      });
  }
}


// waiver: Obsidian's plugin loader takes the plugin class as the bundle's export
module.exports = IconizeReloaderPlugin;
