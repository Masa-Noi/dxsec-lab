// 点検記録の一覧を表示する画面側のコード

async function loadRecords(currentUser) {
  const res = await fetch("/api/records");
  const records = await res.json();
  // 自分の記録だけを表示する（絞り込みは画面側でしかしていない）
  const mine = records.filter((r) => r.owner === currentUser);
  const tbody = document.getElementById("rows");
  tbody.innerHTML = "";
  for (const r of mine) {
    const tr = document.createElement("tr");
    for (const v of [r.id, r.equipment, r.date, r.result]) {
      const td = document.createElement("td");
      td.textContent = v;
      tr.appendChild(td);
    }
    const link = document.createElement("td");
    const a = document.createElement("a");
    a.href = "/records/" + r.id;
    a.textContent = "詳細";
    if (r.result === "異常") {
      tr.style.color = "red";
      a.style.color = "inherit";
    }
    link.appendChild(a);
    tr.appendChild(link);
    tbody.appendChild(tr);
  }
}

async function addRecord(currentUser) {
  const body = {
    equipment: document.getElementById("equipment").value,
    date: document.getElementById("date").value,
    result: document.getElementById("result").value,
    note: document.getElementById("note").value,
  };
  await fetch("/api/records", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  await loadRecords(currentUser);
}
