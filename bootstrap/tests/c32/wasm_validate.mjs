// WebAssembly.validate على كل وحدة في سطر الأوامر: بيطبع اسم اللي ما عدّتش ويخرج ١.
import fs from 'node:fs';
let bad = 0;
for (const path of process.argv.slice(2)) {
  if (!WebAssembly.validate(fs.readFileSync(path))) { console.log(path); bad = 1; }
}
process.exitCode = bad;
