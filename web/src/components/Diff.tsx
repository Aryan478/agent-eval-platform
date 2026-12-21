interface Line { kind: "same" | "add" | "del"; text: string }

export function diffLines(oldSrc: string, newSrc: string): Line[] {
  const o = oldSrc.replace(/\n$/, "").split("\n");
  const n = newSrc.replace(/\n$/, "").split("\n");
  const L = Array.from({ length: o.length + 1 }, () => new Array<number>(n.length + 1).fill(0));
  for (let i = o.length - 1; i >= 0; i--)
    for (let j = n.length - 1; j >= 0; j--)
      L[i][j] = o[i] === n[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out: Line[] = [];
  let i = 0, j = 0;
  while (i < o.length || j < n.length) {
    if (i < o.length && j < n.length && o[i] === n[j]) { out.push({ kind: "same", text: n[j] }); i++; j++; }
    else if (j < n.length && (i >= o.length || L[i][j + 1] > L[i + 1][j])) { out.push({ kind: "add", text: n[j] }); j++; }
    else { out.push({ kind: "del", text: o[i] }); i++; }
  }
  return out;
}

export function Diff({ name, before, after }: { name: string; before: string; after: string }) {
  const lines = diffLines(before, after);
  return (
    <div className="diff">
      <div className="fn">{name}</div>
      <pre>
        {lines.map((l, k) => (
          <span key={k} className={`l${l.kind === "add" ? " a" : l.kind === "del" ? " d" : ""}`}>
            {(l.kind === "add" ? "+ " : l.kind === "del" ? "- " : "  ") + l.text}
          </span>
        ))}
      </pre>
    </div>
  );
}
