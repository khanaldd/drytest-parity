// Shows the probes what the newest budget on the Actual server holds, read with Actual's own package (@actual-app/api).
//
// GET /health: whether the server takes the password. GET /budgets: the names of the budgets.
// GET /accounts: name, balance and number of transactions of every open account.
// GET /payees: every payee with the account it stands for, when it is a transfer payee.
// GET /transactions: account, date, amount, payee and category of every transaction, split lines too.
// GET /halves: transactions that belong to a transfer whose other side is gone.
// GET /funding: for every schedule its amount, its next date and what the budget of this month holds for the category that covers it.
const api = require("@actual-app/api");
const fs = require("fs");
const http = require("http");

const SERVER = "http://server:5006", FOLDER = "/tmp/budgets";
let started = false, loaded = "", queue = Promise.resolve();

async function budget() {
  if (!started) {
    fs.mkdirSync(FOLDER, { recursive: true });
    await api.init({ dataDir: FOLDER, serverURL: SERVER, password: process.env.TESTER_PASSWORD, verbose: false });
    started = true;
  }
  const remote = (await api.getBudgets()).filter((item) => item.groupId && (item.state === "remote" || item.cloudFileId));
  if (!remote.length) return false;
  const newest = remote[remote.length - 1];
  if (loaded !== newest.groupId) {
    await api.downloadBudget(newest.groupId);
    loaded = newest.groupId;
  } else {
    await api.sync();
  }
  return true;
}

async function rows() {
  const answer = await api.aqlQuery(api.q("transactions").select("*").options({ splits: "all" }));
  return answer.data.filter((row) => !row.tombstone);
}

async function names() {
  const accounts = {}, payees = {}, categories = {};
  for (const item of await api.getAccounts()) accounts[item.id] = item.name;
  for (const item of await api.getPayees()) payees[item.id] = item;
  for (const item of await api.getCategories()) categories[item.id] = item.name;
  return { accounts, payees, categories };
}

function shown(row, known) {
  const payee = known.payees[row.payee] || {};
  return { account: known.accounts[row.account] || "", date: row.date, amount: row.amount / 100, payee: payee.transfer_acct ? "Transfer: " + (known.accounts[payee.transfer_acct] || "") : payee.name || "",
    category: known.categories[row.category] || "", split_line: Boolean(row.is_child), transfer: Boolean(row.transfer_id) };
}

const views = {
  "/budgets": async () => (await api.getBudgets()).map((item) => ({ name: item.name })),
  "/accounts": async () => {
    const all = await rows(), found = [];
    for (const item of await api.getAccounts()) {
      if (!item.closed) found.push({ name: item.name, balance: (await api.getAccountBalance(item.id)) / 100, transactions: all.filter((row) => row.account === item.id && !row.is_child).length });
    }
    return found;
  },
  "/payees": async () => {
    const known = await names();
    return Object.values(known.payees).map((item) => ({ name: item.name, stands_for: item.transfer_acct ? known.accounts[item.transfer_acct] || "?" : "" }));
  },
  "/transactions": async () => {
    const known = await names();
    return (await rows()).map((row) => shown(row, known));
  },
  "/halves": async () => {
    const all = await rows(), known = await names(), there = new Set(all.map((row) => row.id));
    return all.filter((row) => row.transfer_id && !there.has(row.transfer_id)).map((row) => shown(row, known));
  },
  "/funding": async () => {
    const now = new Date(), month = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
    const budgeted = [], found = [];
    for (const group of (await api.getBudgetMonth(month)).categoryGroups) for (const item of group.categories || []) if (item.budgeted) budgeted.push({ category: item.name, budgeted: item.budgeted / 100 });
    for (const item of await api.getSchedules()) {
      const amount = Math.abs(typeof item.amount === "object" && item.amount ? item.amount.num1 : item.amount || 0) / 100;
      const [year, next] = String(item.next_date || "0-0").split("-").map(Number);
      const months = (year - now.getFullYear()) * 12 + next - now.getMonth() - 1;
      const every = item.date && item.date.frequency === "monthly" ? item.date.interval || 1 : 0;
      for (const held of budgeted.length ? budgeted : [{ category: "", budgeted: 0 }]) {
        found.push({ schedule: item.name || "", amount, every_months: every, months_left: months, ...held,
          share: months > 0 ? Math.round((amount / (months + 1)) * 100) / 100 : amount, share_without_its_own_month: months > 0 ? Math.round((amount / months) * 100) / 100 : amount });
      }
    }
    return found;
  },
};

async function answer(path) {
  if (path === "/health") {
    const reply = await fetch(SERVER + "/account/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ loginMethod: "password", password: process.env.TESTER_PASSWORD }) });
    const body = await reply.json();
    return [reply.ok && body.status === "ok" ? 200 : 401, { signed_in: reply.ok && body.status === "ok" }];
  }
  if (!views[path]) return [404, { error: "unknown path" }];
  return [200, (await budget()) ? await views[path]() : []];
}

process.on("unhandledRejection", (error) => console.error("unhandled", String(error).slice(0, 200)));
http.createServer((request, reply) => {
  const path = request.url.split("?")[0];
  queue = queue.then(() => answer(path)).catch((error) => { loaded = ""; return [502, { error: String((error && error.message) || error).slice(0, 300) }]; }).then(([status, found]) => {
    const data = JSON.stringify(found);
    reply.writeHead(status, { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(data) });
    reply.end(data);
  });
}).listen(Number(process.env.ADAPTER_PORT), "0.0.0.0");
