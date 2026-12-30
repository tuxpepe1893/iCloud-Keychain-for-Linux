// Offline popup check. No Chrome profile or D-Bus access.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

class Element {
  children = [];
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren() { this.children.length = 0; }
  addEventListener(name, listener) { this[name] = listener; }
}
class Input {
  constructor(type) { this.type = type; this.isConnected = true; this.autocomplete = ""; }
  getClientRects() { return [{}]; }
  get value() { return this.val || ""; }
  set value(value) { this.val = value; }
  dispatchEvent() {}
}

async function test() {
  const origin = "https://login.example.invalid";
  const nodes = {status: {}, list: new Element(), site: {}};
  const inputs = [new Input("email"), new Input("password")];
  const sent = [];
  const window = {close() {}};
  window.top = window;
  const context = {
    window, location: {origin, protocol: "https:", href: origin + "/login"}, URL,
    document: {getElementById: id => nodes[id], createElement: () => new Element(),
               querySelectorAll: () => inputs},
    HTMLInputElement: Input, Event, getComputedStyle: () => ({visibility: "visible", opacity: "1"}),
    chrome: {
      tabs: {query: async () => [{id: 4, url: origin + "/login"}]},
      runtime: {sendNativeMessage: async (host, message) => {
        assert.equal(host, "org.icp.kde");
        assert.equal(message.origin, origin);
        sent.push(message.cmd);
        if (message.cmd === "list") return {ok: true, accounts: [{id: "1", username: "example"}]};
        return {ok: true, username: "example", password: "synthetic"};
      }},
      scripting: {executeScript: async ({target, func, args}) => {
        assert.equal(target.tabId, 4);
        if (args) assert.equal(target.documentIds[0], "this-page");
        return [{documentId: "this-page", result: func(...(args || []))}];
      }}
    }
  };
  await vm.runInNewContext(fs.readFileSync("chrome/popup.js", "utf8"), context);
  const row = nodes.list.children[0];
  await row.click({isTrusted: false});
  assert.deepEqual(sent, ["list"]);
  assert.equal(inputs[1].value, "");
  await row.click({isTrusted: true});
  assert.deepEqual(sent, ["list", "fill"]);
  assert.equal(inputs[0].value, "example");
  assert.equal(inputs[1].value, "synthetic");
  inputs[1].value = "";
  inputs[1].form = {action: "https://elsewhere.invalid/"};
  assert.equal(context.fill(origin, "example", "synthetic"), false);
  inputs[1].form = null;
  assert.equal(context.fill("https://elsewhere.invalid", "example", "synthetic"), false);
  assert.equal(inputs[1].value, "");
  console.log("Popup selection, top-level document binding and form checks passed.");
}
test().catch(e => { console.error(e); process.exitCode = 1; });
