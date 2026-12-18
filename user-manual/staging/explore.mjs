import { signIn } from "./client.mjs";
const who = process.argv[2] ?? "anita.desai";
const s = await signIn(who);
const [what, ...rest] = process.argv.slice(3);
const show = (x) => console.log(JSON.stringify(x, null, 1).slice(0, Number(process.env.MAX ?? 6000)));
if (what === "get") show(await s.get(rest[0]));
else {
  const home = await s.get("/ideas/home-summary");
  show(home);
}
