import { mkdir, readFile, writeFile } from "node:fs/promises";
import { build } from "esbuild";

const destination = "custom_components/xsense/frontend/vendor/videojs";
await mkdir(destination, { recursive: true });
const result = await build({
  stdin: {
    contents: `import '@videojs/html/video/player';
      import '@videojs/html/video/neutral-skin';
      import '@videojs/html/i18n';`,
    resolveDir: process.cwd(),
  },
  bundle: true, format: "esm", minify: true, sourcemap: false,
  target: ["chrome111", "firefox114", "safari17"],
  metafile: true, legalComments: "eof",
  outfile: `${destination}/videojs.min.js`,
});
const packages = new Set(Object.keys(result.metafile.inputs)
  .filter(path => path.startsWith("node_modules/"))
  .map(path => {
    const parts = path.slice("node_modules/".length).split("/");
    return parts[0].startsWith("@") ? parts.slice(0, 2).join("/") : parts[0];
  }));
const licenses = [];
for (const name of [...packages].sort()) {
  const root = `node_modules/${name}`;
  const metadata = JSON.parse(await readFile(`${root}/package.json`, "utf8"));
  let text;
  for (const filename of ["LICENSE", "LICENSE.md", "LICENSE.txt", "license", "LICENSE.rst"]) {
    try { text = await readFile(`${root}/${filename}`, "utf8"); break; }
    catch (error) { if (error.code !== "ENOENT") throw error; }
  }
  if (!text) throw new Error(`Missing license for ${name}`);
  licenses.push(`${name}@${metadata.version}\n${text}`);
}
await writeFile(`${destination}/LICENSES.txt`, licenses.join("\n\n----------\n\n"));
