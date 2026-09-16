// عين — الجزء الشغّال من الإضافة (O-3 وO-4). من غير اعتماديات: المترجم نفسه هو الخادم.
//
// * التشخيصات: عند الفتح والحفظ بيتنده `عين افحص ملف.عين --تشخيص_json`، وكل سطر JSON بيبقى تشخيص في
//   المحرر. الأعمدة جاية بالحروف (نقاط يونيكود) وVS Code بيعدّ وحدات UTF-16، فبتتحوّل من نص السطر.
// * التعريف والنوع (O-3): `عين افحص ملف.عين --عند سطر:عمود` بيرجّع سطر JSON باللي عند الموضع (نوعه، وصنفه، واتعرّف
//   فين). بيشتغل على الملف المحفوظ: لو فيه تعديلات ما اتحفظتش مفيش إجابة، بدل إجابة على نص تاني.
// * التنسيق: `عين نسّق` على نسخة مؤقتة من النص اللي في المحرر (مش اللي على القرص)، والناتج بيستبدل الملف كله.
// * «اعرض من اليمين للشمال»: VS Code مفيهوش اتجاه فقرة لكل ملف (O-4)، فاللوحة دي بتعرض نفس الملف
//   بـ`dir="rtl"` وبتتحدّث مع كل تعديل — للقراية جنب المحرر، مش بديل عنه.

"use strict";

const vscode = require("vscode");
const cp = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

const LANG = "ain";

function compilerPath() {
  return vscode.workspace.getConfiguration("ain").get("compilerPath") || "عين";
}

function libraryArgs() {
  const lib = vscode.workspace.getConfiguration("ain").get("libraryPath");
  return lib ? ["--مكتبة", lib] : [];
}

// عمود بالحروف (من واحد) ← عمود بوحدات UTF-16 (من صفر) على نص السطر.
function utf16Column(lineText, codePointColumn) {
  let units = 0;
  let points = 0;
  for (const ch of lineText) {
    if (points >= codePointColumn - 1) break;
    units += ch.length;
    points += 1;
  }
  return units;
}

function toRange(document, d) {
  if (!d.line) return new vscode.Range(0, 0, 0, 0);
  const startLine = Math.max(0, d.line - 1);
  const endLine = Math.max(startLine, (d.endLine || d.line) - 1);
  const startText = startLine < document.lineCount ? document.lineAt(startLine).text : "";
  const endText = endLine < document.lineCount ? document.lineAt(endLine).text : "";
  const start = new vscode.Position(startLine, utf16Column(startText, d.col || 1));
  let end = new vscode.Position(endLine, utf16Column(endText, d.endCol || d.col || 1));
  if (end.isEqual(start)) end = start.translate(0, 1);
  return new vscode.Range(start, end);
}

function severity(s) {
  if (s === "error") return vscode.DiagnosticSeverity.Error;
  if (s === "warning") return vscode.DiagnosticSeverity.Warning;
  return vscode.DiagnosticSeverity.Information;
}

function check(document, collection, output) {
  if (document.languageId !== LANG || document.uri.scheme !== "file") return;
  const file = document.uri.fsPath;
  const args = ["افحص", file, ...libraryArgs(), "--تشخيص_json"];
  cp.execFile(compilerPath(), args, { cwd: path.dirname(file), maxBuffer: 16 << 20, windowsHide: true },
    (err, stdout, stderr) => {
      if (err && err.code === "ENOENT") {
        output.appendLine(`مش لاقي المترجم «${compilerPath()}» — حط المسار في الإعداد ain.compilerPath`);
        return;
      }
      const byFile = new Map();
      for (const line of String(stderr).split(/\r?\n/)) {
        if (!line.startsWith("{")) continue;
        let d;
        try { d = JSON.parse(line); } catch { continue; }
        const target = d.file ? path.resolve(path.dirname(file), d.file) : file;
        const doc = vscode.workspace.textDocuments.find((t) => t.uri.fsPath === target) || document;
        const diag = new vscode.Diagnostic(toRange(doc, d), d.message, severity(d.severity));
        diag.code = d.code;
        diag.source = "عين";
        if (d.notes && d.notes.length) diag.message += "\n" + d.notes.map((n) => "ملحوظة: " + n).join("\n");
        if (!byFile.has(target)) byFile.set(target, []);
        byFile.get(target).push(diag);
      }
      collection.delete(document.uri);
      if (!byFile.has(file)) collection.set(document.uri, []);
      for (const [target, list] of byFile) collection.set(vscode.Uri.file(target), list);
    });
}

// عمود بوحدات UTF-16 (من صفر) ← عمود بالحروف (من واحد).
function codePointColumn(lineText, utf16) {
  let units = 0;
  let points = 0;
  for (const ch of lineText) {
    if (units >= utf16) break;
    units += ch.length;
    points += 1;
  }
  return points + 1;
}

function query(document, position) {
  return new Promise((resolve) => {
    if (document.isDirty || document.uri.scheme !== "file") { resolve(null); return; }
    const file = document.uri.fsPath;
    const col = codePointColumn(document.lineAt(position.line).text, position.character);
    const args = ["افحص", file, ...libraryArgs(), "--تشخيص_json", "--عند", `${position.line + 1}:${col}`];
    cp.execFile(compilerPath(), args, { cwd: path.dirname(file), maxBuffer: 16 << 20, windowsHide: true },
      (err, stdout) => {
        for (const line of String(stdout).split(/\r?\n/)) {
          if (!line.startsWith("{")) continue;
          try {
            const r = JSON.parse(line);
            resolve(r.found ? r : null);
            return;
          } catch { /* سطر تاني */ }
        }
        resolve(null);
      });
  });
}

const KINDS = { "محلي": "متغير محلي", "معامل": "معامل", "عام": "متغير عام", "دالة": "دالة" };

async function hover(document, position) {
  const r = await query(document, position);
  if (!r) return null;
  const head = r.kind ? `${KINDS[r.kind] || r.kind} «${r.name}»: ` : "";
  const md = new vscode.MarkdownString();
  md.appendCodeblock(head + r.type, "ain");
  return new vscode.Hover(md, toRange(document, r));
}

async function definition(document, position) {
  const r = await query(document, position);
  if (!r || !r.def) return null;
  const target = r.def.file;
  let doc = vscode.workspace.textDocuments.find((t) => t.uri.fsPath === target);
  if (!doc) {
    try { doc = await vscode.workspace.openTextDocument(vscode.Uri.file(target)); } catch { return null; }
  }
  const lineText = r.def.line - 1 < doc.lineCount ? doc.lineAt(r.def.line - 1).text : "";
  const pos = new vscode.Position(r.def.line - 1, utf16Column(lineText, r.def.col));
  return new vscode.Location(vscode.Uri.file(target), pos);
}

function format(document) {
  return new Promise((resolve) => {
    const tmp = path.join(os.tmpdir(), `ain-fmt-${process.pid}-${Date.now()}.عين`);
    fs.writeFileSync(tmp, document.getText(), "utf8");
    cp.execFile(compilerPath(), ["نسّق", tmp], { maxBuffer: 64 << 20, windowsHide: true }, (err, stdout) => {
      fs.unlink(tmp, () => {});
      if (err) { resolve([]); return; }
      const whole = new vscode.Range(0, 0, document.lineCount, 0);
      resolve([vscode.TextEdit.replace(whole, String(stdout))]);
    });
  });
}

// ── اللوحة من اليمين للشمال ──

const KEYWORDS = ["دالة", "رجّع", "رجع", "خلي", "حط", "ثابت", "نوع", "يا", "صفة", "طبّق", "طبق", "عام", "هات", "من",
  "باسم", "بره", "اتحاد", "بعدين", "على", "مسؤوليتي", "لو", "والا", "ولا", "طول", "ما", "لحد", "لف", "لكل", "في",
  "اخرج", "كمّل", "كمل", "شوف", "يبقى", "فيه", "مفيش", "صح", "غلط", "ده", "أي", "زي", "و", "أو", "مش", "ياخد"];

function escapeHtml(s) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function highlight(text) {
  const kw = new Set(KEYWORDS);
  return text.split("\n").map((line) => {
    const c = line.indexOf("//");
    const code = c >= 0 ? line.slice(0, c) : line;
    const comment = c >= 0 ? line.slice(c) : "";
    const parts = code.split(/("(?:[^"\\]|\\.)*")/);
    const body = parts.map((p, i) => {
      if (i % 2 === 1) return `<span class="s">${escapeHtml(p)}</span>`;
      return escapeHtml(p).replace(/[؀-ۿ_٠-٩]+/g, (w) => (kw.has(w) ? `<span class="k">${w}</span>` : w));
    }).join("");
    return body + (comment ? `<span class="c">${escapeHtml(comment)}</span>` : "");
  }).join("\n");
}

function rtlHtml(document) {
  return `<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<style>
body{margin:0;padding:12px 16px;background:var(--vscode-editor-background);color:var(--vscode-editor-foreground)}
pre{margin:0;font-family:Dubai,"Noto Sans Arabic","Kawkab Mono",monospace;font-size:var(--vscode-editor-font-size,15px);
line-height:1.7;white-space:pre;direction:rtl;text-align:right;unicode-bidi:plaintext}
.k{color:var(--vscode-debugTokenExpression-name,#c586c0);font-weight:600}.s{color:var(--vscode-debugTokenExpression-string,#ce9178)}
.c{color:var(--vscode-descriptionForeground,#6a9955)}
</style></head><body><pre>${highlight(document.getText())}</pre></body></html>`;
}

function activate(context) {
  const collection = vscode.languages.createDiagnosticCollection("ain");
  const output = vscode.window.createOutputChannel("عين");
  context.subscriptions.push(collection, output);

  context.subscriptions.push(
    vscode.workspace.onDidOpenTextDocument((d) => check(d, collection, output)),
    vscode.workspace.onDidSaveTextDocument((d) => check(d, collection, output)),
    vscode.workspace.onDidCloseTextDocument((d) => collection.delete(d.uri)),
    vscode.languages.registerDocumentFormattingEditProvider(LANG, { provideDocumentFormattingEdits: format }),
    vscode.languages.registerHoverProvider(LANG, { provideHover: hover }),
    vscode.languages.registerDefinitionProvider(LANG, { provideDefinition: definition }),
  );
  for (const d of vscode.workspace.textDocuments) check(d, collection, output);

  context.subscriptions.push(vscode.commands.registerCommand("ain.showRtl", () => {
    const editor = vscode.window.activeTextEditor;
    if (!editor || editor.document.languageId !== LANG) return;
    const doc = editor.document;
    const panel = vscode.window.createWebviewPanel("ainRtl", "↩ " + path.basename(doc.fileName),
      vscode.ViewColumn.Beside, { enableScripts: false });
    panel.webview.html = rtlHtml(doc);
    const sub = vscode.workspace.onDidChangeTextDocument((e) => {
      if (e.document === doc) panel.webview.html = rtlHtml(doc);
    });
    panel.onDidDispose(() => sub.dispose());
  }));
}

function deactivate() {}

module.exports = { activate, deactivate, utf16Column, codePointColumn, highlight };
