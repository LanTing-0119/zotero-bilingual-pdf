import { build } from "esbuild";
import AdmZip from "adm-zip";
import {
  cp,
  mkdir,
  readFile,
  rm,
  writeFile,
} from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = dirname(fileURLToPath(import.meta.url));
const buildDir = join(root, "build");
const stageDir = join(buildDir, "stage");
const packageJSON = JSON.parse(
  await readFile(join(root, "package.json"), "utf8"),
);
const artifactName = `zotero-bilingual-pdf-${packageJSON.version}.xpi`;
await rm(buildDir, { recursive: true, force: true });
await mkdir(join(stageDir, "chrome/content/scripts"), { recursive: true });
await mkdir(join(stageDir, "chrome/content"), { recursive: true });
await mkdir(join(stageDir, "locale/zh-CN"), { recursive: true });
await mkdir(join(stageDir, "locale/en-US"), { recursive: true });

await build({
  entryPoints: [join(root, "src/index.ts")],
  outfile: join(stageDir, "chrome/content/scripts/bilingual-pdf.js"),
  bundle: true,
  format: "iife",
  target: "firefox140",
  platform: "browser",
});

for (const file of ["manifest.json", "bootstrap.js", "prefs.js"]) {
  await cp(join(root, file), join(stageDir, file));
}
for (const file of ["queue.xhtml", "settings.xhtml", "ui.css"]) {
  await cp(join(root, "chrome/content", file), join(stageDir, "chrome/content", file));
}
for (const locale of ["zh-CN", "en-US"]) {
  await cp(
    join(root, "locale", locale, "bilingual-pdf.ftl"),
    join(stageDir, "locale", locale, "bilingual-pdf.ftl"),
  );
}
const archive = new AdmZip();
archive.addLocalFolder(stageDir);
archive.writeZip(join(buildDir, artifactName));
console.log(join(buildDir, artifactName));
