"use strict";
const statusLine = document.getElementById("status");
const list = document.getElementById("list");

async function native(message) {
  const response = await chrome.runtime.sendNativeMessage("org.icp.kde", message);
  if (!response.ok) throw new Error(response.error);
  return response;
}

// Inject only on explicit selection, into the same top-level document we checked.
function fill(origin, username, password) {
  if (window !== window.top || location.origin !== origin || location.protocol !== "https:") return false;
  const visible = el => !el.disabled && !el.readOnly && el.getClientRects().length &&
    getComputedStyle(el).visibility === "visible" && Number(getComputedStyle(el).opacity) > 0;
  const fields = [...document.querySelectorAll("input")].filter(visible);
  const passwords = fields.filter(el => el.type === "password");
  if (passwords.length > 1 || passwords[0]?.autocomplete.includes("new-password")) return false;
  const pw = passwords[0];
  const users = fields.filter(el => (!pw || el.form === pw.form) &&
    (el.type === "email" || (el.type === "text" &&
      (el.autocomplete.includes("username") || /^(user(name)?|email|login)$/i.test(el.name)))));
  const user = users.length === 1 ? users[0] : null;
  const form = (pw || user)?.form;
  if (form && new URL(form.action, location.href).origin !== origin) return false;
  if (user?.value && user.value !== username) return false;
  function write(el, value) {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
    for (const type of ["input", "change"]) el.dispatchEvent(new Event(type, {bubbles: true}));
  }
  if (user && username) write(user, username);
  if (pw && pw.type === "password" && pw.isConnected && visible(pw)) write(pw, password);
  return Boolean(pw || (user && username));
}

async function openPopup() {
  const [tab] = await chrome.tabs.query({active: true, currentWindow: true});
  if (!tab?.url?.startsWith("https://")) throw new Error("Open an HTTPS login page.");
  const url = new URL(tab.url);
  if (url.port) throw new Error("Only standard HTTPS sites are supported.");
  document.getElementById("site").textContent = url.hostname;
  const [{documentId, result}] = await chrome.scripting.executeScript({
    target: {tabId: tab.id}, func: () => location.origin
  });
  if (!documentId || result !== url.origin) throw new Error("Page changed. Reopen this popup.");
  const {accounts} = await native({cmd: "list", origin: url.origin});
  statusLine.textContent = accounts.length ? "Choose a login to fill this page." : "No login for this exact host.";
  for (const account of accounts) {
    const row = document.createElement("button");
    const text = document.createElement("bdi");
    text.textContent = account.username || "(no username)";
    if (account.group) text.textContent += " · " + account.group;
    const action = document.createElement("span");
    action.textContent = "Fill";
    row.append(text, action);
    row.addEventListener("click", async event => {
      if (!event.isTrusted) return;
      list.replaceChildren();
      statusLine.textContent = "Filling…";
      try {
        const {username, password} = await native({cmd: "fill", origin: url.origin, id: account.id});
        const [response] = await chrome.scripting.executeScript({
          target: {tabId: tab.id, documentIds: [documentId]},
          func: fill, args: [url.origin, username, password]
        });
        if (response.result) window.close();
        else statusLine.textContent = "No unambiguous sign-in form. Check the page and try again.";
      } catch {
        statusLine.textContent = "Unable to fill. Check the site and unlock KWallet, then reopen.";
      }
    });
    list.append(row);
  }
}
openPopup().catch(error => { statusLine.textContent = error.message; });
