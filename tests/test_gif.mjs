import fs from "fs";
import vm from "vm";
import { fileURLToPath } from "url";
import path from "path";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const code = fs.readFileSync(path.join(root, "frontend/omggif.js"), "utf8");
const context = { Uint8Array, Array, Object, Error, Math };
vm.createContext(context);
vm.runInContext(code, context);
const GifWriter = vm.runInContext("GifWriter", context);
const GifReader = vm.runInContext("GifReader", context);

if (typeof GifWriter !== "function" || typeof GifReader !== "function") {
  throw new Error("GifWriter/GifReader were not loaded");
}

const palette = [0x000000, 0xff3366, 0x22cc88, 0x2222ff];
const width = 8;
const height = 6;
const buf = new Uint8Array(4096);
const writer = new GifWriter(buf, width, height, { palette, loop: 0 });
const first = new Uint8Array(width * height).fill(1);
const second = new Uint8Array(width * height).fill(2);
writer.addFrame(0, 0, width, height, first, { delay: 8, disposal: 1 });
writer.addFrame(0, 0, width, height, second, { delay: 12, disposal: 1 });
const end = writer.end();
if (end > buf.length || buf[end - 1] !== 0x3b) {
  throw new Error("gif trailer missing");
}

const reader = new GifReader(buf.subarray(0, end));
if (reader.numFrames() !== 2) throw new Error("expected 2 frames");
if (reader.loopCount() !== 0) throw new Error("expected infinite loop");
if (reader.width !== width || reader.height !== height) throw new Error("size");

const pixels = new Uint8Array(width * height * 4);
reader.decodeAndBlitFrameBGRA(0, pixels);
if (pixels[2] !== 0xff || pixels[1] !== 0x33 || pixels[0] !== 0x66 || pixels[3] !== 255) {
  throw new Error("frame 1 color mismatch " + [...pixels.slice(0, 4)]);
}
reader.decodeAndBlitFrameBGRA(1, pixels);
if (pixels[0] !== 0x88 || pixels[1] !== 0xcc || pixels[2] !== 0x22) {
  throw new Error("frame 2 color mismatch " + [...pixels.slice(0, 4)]);
}
const info = reader.frameInfo(1);
if (info.delay !== 12) throw new Error("delay");
console.log("ok   gif roundtrip");
