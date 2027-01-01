// Pruebas de la lógica de planes y de la página (node --test, sin red).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  planVigente, puede, plazoIncluido, ultimaPorPlazo, serie, configValida,
} from "../web/planes.js";

const ahora = new Date("2026-12-22T15:00:00Z");

test("plan vigente", () => {
  assert.equal(planVigente(null, ahora), "free");
  assert.equal(planVigente({ plan: "free" }, ahora), "free");
  assert.equal(planVigente({ plan: "pro", pro_hasta: null }, ahora), "pro");
  assert.equal(planVigente({ plan: "pro", pro_hasta: "2027-01-22T00:00:00Z" }, ahora), "pro");
  assert.equal(planVigente({ plan: "pro", pro_hasta: "2026-12-01T00:00:00Z" }, ahora), "free");
  assert.equal(planVigente({ plan: "pro", pro_hasta: "cualquier cosa" }, ahora), "free");
});

test("qué incluye cada plan", () => {
  assert.equal(plazoIncluido("free", "1D"), true);
  assert.equal(plazoIncluido("free", "30D"), false);
  assert.equal(plazoIncluido("pro", "30D"), true);
  assert.equal(puede("free", "alertas"), false);
  assert.equal(puede("pro", "alertas"), true);
  assert.equal(puede("desconocido", "exportar"), false);
});

test("última tasa por plazo y serie ordenada", () => {
  const filas = [
    { ts: "2026-12-22T14:00:00Z", plazo: "1D", tna: "22.5" },
    { ts: "2026-12-22T15:00:00Z", plazo: "1D", tna: 22.9 },
    { ts: "2026-12-22T15:00:00Z", plazo: "7D", tna: 23.1 },
    { ts: "2026-12-22T15:00:00Z", plazo: "90D", tna: 30 },
    { ts: "2026-12-22T15:00:00Z", plazo: "7D", tna: "x" },
  ];
  const u = ultimaPorPlazo(filas);
  assert.deepEqual(Object.keys(u).sort(), ["1D", "7D"]);
  assert.equal(u["1D"].tna, 22.9);
  const s = serie(filas, "1D");
  assert.deepEqual(s.map((p) => p.v), [22.5, 22.9]);
});

test("config: placeholders, URL y clave secreta", () => {
  assert.equal(configValida(null).length, 1);
  assert.ok(configValida({ supabaseUrl: "https://tu-proyecto.supabase.co", supabaseAnonKey: "PEGAR-LA-CLAVE-PUBLICA" }).length >= 2);
  assert.ok(configValida({ supabaseUrl: "http://abc.supabase.co", supabaseAnonKey: "sb_publishable_x" }).length >= 1);
  assert.deepEqual(configValida({ supabaseUrl: "https://abcd.supabase.co", supabaseAnonKey: "sb_publishable_x" }), []);
  const secreta = configValida({ supabaseUrl: "https://abcd.supabase.co", supabaseAnonKey: "sb_secret_x" });
  assert.match(secreta.join(" "), /secreta/);
  const jwt = (rol) => ["e30", Buffer.from(JSON.stringify({ role: rol })).toString("base64url"), "firma"].join(".");
  assert.match(configValida({ supabaseUrl: "https://abcd.supabase.co", supabaseAnonKey: jwt("service_role") }).join(" "), /secreta/);
  assert.deepEqual(configValida({ supabaseUrl: "https://abcd.supabase.co", supabaseAnonKey: jwt("anon") }), []);
});

test("cada id que usa app.js existe en index.html", () => {
  const html = readFileSync(new URL("../web/index.html", import.meta.url), "utf8");
  const js = readFileSync(new URL("../web/app.js", import.meta.url), "utf8");
  const usados = new Set([...js.matchAll(/(?:\$|mostrar)\("([\w-]+)"/g)].map((m) => m[1]));
  usados.add("aviso");
  for (const id of ["entrar", "fuera", "dentro", "plan", "tarjetas", "grafico"]) assert.ok(usados.has(id), id);
  for (const id of usados) assert.match(html, new RegExp(`id="${id}"`), `falta #${id}`);
});

test("app.js pide login con Google y PKCE", () => {
  const js = readFileSync(new URL("../web/app.js", import.meta.url), "utf8");
  assert.match(js, /signInWithOAuth\(\{\s*provider: "google"/);
  assert.match(js, /flowType: "pkce"/);
  assert.doesNotMatch(js, /innerHTML/);
});
