// Every common file type lands in the right category (left side of the TezDM window)
const fs = require("fs"), vm = require("vm"), path = require("path");
const ctx = {}; vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "web", "common.js"), "utf8") + ";this.catOf=catOf;", ctx);
const want = {
  documents: "pdf doc docx xls xlsx xlsm ppt pptx pps ppsx odt ods odp rtf txt csv tsv md epub mobi azw3 djvu xps json xml html htm srt vtt log",
  music: "mp3 m4a m4b aac wav flac ogg oga opus wma aif aiff amr ape mid midi mka ac3 weba",
  video: "mp4 m4v mkv webm avi mov wmv flv f4v 3gp mpg mpeg m2ts mts ts vob ogv rmvb asf",
  compressed: "zip rar 7z tar gz tgz bz2 xz zst lz lzma cab iso img dmg 001",
  programs: "exe msi msix appx apk xapk apks aab bat cmd jar deb rpm appimage pkg",
  images: "jpg jpeg png gif webp bmp svg ico tif tiff heic heif avif psd jfif",
};
let bad = 0, n = 0;
for (const [cat, exts] of Object.entries(want)) {
  for (const e of exts.split(" ")) {
    n++;
    const got = ctx.catOf({ name: "File Name." + e.toUpperCase(), kind: "file" }).id;
    if (got !== cat) { bad++; console.log(`FAIL .${e}: ${got}, want ${cat}`); }
  }
}
console.log(`${n - bad}/${n} file types in the right category`);
process.exit(bad ? 1 : 0);
