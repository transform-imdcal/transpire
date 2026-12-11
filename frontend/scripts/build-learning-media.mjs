#!/usr/bin/env node
/**
 * Builds the Learning Center media for "How to submit an idea" from the Remotion project.
 *
 *   node scripts/build-learning-media.mjs            # timings, screenshots, poster and both video encodes
 *   node scripts/build-learning-media.mjs --no-video # timings and screenshots only (fast)
 *
 * Reads   ../promo-video (scene order and timing constants, voice clip lengths, screenshots and rects)
 * Writes  public/media/learn/submit-an-idea/   web video (1080p and 720p, faststart), poster, screenshots
 *         lib/learn/submit-an-idea.media.json   chapter start times and the screenshot rects the guide uses
 *
 * Re-run it after re-rendering the video so the chapter strip stays in step with it.
 *
 * The videos are not committed. In production they are played from S3: a platform
 * administrator uploads the videos and poster in Administration → Learning media (DEPLOY.md 18).
 * The screenshots are committed and served by the app.
 */
import { execFileSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const frontend = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const promo = resolve(frontend, "../promo-video");
const slug = "submit-an-idea";
const outDir = join(frontend, "public/media/learn", slug);
const guideFile = join(frontend, "lib/learn/guides/submit-an-idea.ts");
const mediaFile = join(frontend, "lib/learn/submit-an-idea.media.json");
const withVideo = !process.argv.includes("--no-video");

const read = (path) => readFileSync(join(promo, path), "utf8");
const dataTs = read("src/howto/data.ts");
const constant = (name) => {
  const match = dataTs.match(new RegExp(`export const ${name} = (\\d+);`));
  if (!match) throw new Error(`${name} not found in src/howto/data.ts`);
  return Number(match[1]);
};
const FPS = constant("FPS"), LEAD = constant("LEAD"), TAIL = constant("TAIL"), FADE = constant("FADE");
const INTRO_LEAD = constant("INTRO_LEAD"), OUTRO = constant("OUTRO"), BREAK_FRAMES = constant("BREAK_FRAMES");
// Section cards between steps are music only and have a fixed length.
const breaks = new Set([...dataTs.match(/export const BREAKS[^=]*= \{([\s\S]*?)\n\};/)[1].matchAll(/"([^"]+)":/g)].map((m) => m[1]));
const scenes = [...dataTs.match(/export const SCENES = \[([\s\S]*?)\]/)[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
const durations = JSON.parse(read("src/howto/vo-durations.json"));

// Scene i starts after the earlier scenes, each overlapping the next by the crossfade (TransitionSeries).
// Mirrors sceneFrames() in promo-video/src/howto/data.ts.
const sceneFrames = (id) => (breaks.has(id) ? BREAK_FRAMES : (id === scenes[0] ? INTRO_LEAD : LEAD) + Math.ceil(durations[id] * FPS) + TAIL);
const starts = {};
let frame = 0;
for (const id of scenes) { starts[id] = Math.round((frame / FPS) * 100) / 100; frame += sceneFrames(id) - FADE; }
const totalFrames = frame + FADE + OUTRO;

// Screenshots: copy only those the guide names, with the rects it can focus on.
const shots = JSON.parse(read("src/howto/shots.json"));
const home = {};
for (const m of dataTs.match(/export const HOME = \{([\s\S]*?)\n\};/)[1].matchAll(/(\w+): \{ x: (\d+), y: (\d+), w: (\d+), h: (\d+) \}/g)) {
  home[m[1]] = { x: +m[2], y: +m[3], w: +m[4], h: +m[5] };
}
for (const name of ["home", "home-draft", "home-draft2"]) shots[name] = { ...shots[name], rects: { ...shots[name].rects, ...home } };
// Rects the video scenes place by hand (Home, Inbox, the idea page), which the capture doesn't measure.
for (const [name, rects] of Object.entries(JSON.parse(read("src/howto/extra-rects.json")))) {
  shots[name] = { ...shots[name], rects: { ...shots[name].rects, ...rects } };
}

const guide = readFileSync(guideFile, "utf8");
// Literal beats, plus the flipbook frames typing("prefix", ["01", ...]) expands to.
const flipbooks = [...guide.matchAll(/typing\("([a-z0-9-]+)", \[([^\]]*)\]/g)]
  .flatMap((m) => [...m[2].matchAll(/"([^"]+)"/g)].map((n) => `${m[1]}-${n[1]}`));
const used = [...new Set([...[...guide.matchAll(/shot: "([a-z0-9-]+)"/g)].map((m) => m[1]), ...flipbooks])];
const missing = used.filter((name) => !shots[name]);
if (missing.length) throw new Error(`Guide names screenshots that don't exist: ${missing.join(", ")}`);

const shotsOut = join(outDir, "shots");
rmSync(shotsOut, { recursive: true, force: true });
mkdirSync(shotsOut, { recursive: true });
const shotData = {};
for (const name of used) {
  copyFileSync(join(promo, "public/howto/shots", `${name}.png`), join(shotsOut, `${name}.png`));
  const rects = Object.fromEntries(Object.entries(shots[name].rects).filter(([key]) => !key.startsWith("opt:")));
  shotData[name] = { h: shots[name].h, rects };
}

writeFileSync(mediaFile, `${JSON.stringify({ duration: Math.round((totalFrames / FPS) * 100) / 100, starts, shots: shotData }, null, 2)}\n`);
console.log(`Timings: ${scenes.length} scenes, ${(totalFrames / FPS).toFixed(1)} s. Screenshots: ${used.length} copied.`);

if (withVideo) {
  const source = join(promo, "out/how-to-submit-idea.mp4");
  if (!existsSync(source)) throw new Error(`Render the video first: ${source}`);
  const ffmpeg = (args) => execFileSync("ffmpeg", ["-y", "-v", "error", ...args], { stdio: "inherit" });
  const encode = (height, crf, file) => ffmpeg([
    "-i", source, "-vf", `scale=-2:${height}`, "-c:v", "libx264", "-preset", "slow", "-tune", "stillimage", "-crf", String(crf),
    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", join(outDir, file),
  ]);
  encode(1080, 26, "video-1080.mp4");
  encode(720, 27, "video-720.mp4");
  // The rendered poster (title card, no captions) when there is one; otherwise a frame of the intro.
  const poster = join(promo, "out/how-to-submit-idea-poster.png");
  ffmpeg([...(existsSync(poster) ? ["-i", poster] : ["-ss", "4", "-i", source, "-frames:v", "1"]), "-vf", "scale=1280:-2", "-q:v", "4", join(outDir, "poster.jpg")]);
  for (const file of readdirSync(outDir).filter((f) => !f.startsWith("shots"))) {
    console.log(`${file}: ${(readFileSync(join(outDir, file)).length / 1e6).toFixed(1)} MB`);
  }
}
