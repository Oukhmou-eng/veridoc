import { useRef, useState } from "react";
import { DEMO_FIELDS, FIELD_LABELS } from "./demoFields.js";

const ACCEPT = ".pdf,.docx,.xlsx,.jpg,.jpeg,.png,.tif,.tiff,.bmp,.webp";

const fmtBytes = (n) => {
  if (n < 1024) return `${n} o`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} Ko`;
  return `${(n / (1024 * 1024)).toFixed(2)} Mo`;
};

const fmtConf = (c) => `${(c * 100).toFixed(1)} %`;

function confClass(c) {
  if (c >= 0.9) return "conf conf-high";
  if (c >= 0.7) return "conf conf-mid";
  return "conf conf-low";
}

export default function App() {
  const inputRef = useRef(null);
  const [file, setFile] = useState(null);
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [sort, setSort] = useState({ key: "name", asc: true });

  function loadFile(f) {
    if (!f) return;
    setFile(f);
    setLoading(true);
    // L'extraction réelle viendra de l'API (pour l'instant : table de démonstration).
    setTimeout(() => {
      setRows(DEMO_FIELDS.map((r, i) => ({ ...r, id: `${r.name}-${i}`, order: i + 1 })));
      setLoading(false);
    }, 400);
  }

  function onDrop(e) {
    e.preventDefault();
    setDragOver(false);
    const f = e.dataTransfer.files?.[0];
    if (f) loadFile(f);
  }

  function clearAll() {
    setFile(null);
    setRows([]);
    if (inputRef.current) inputRef.current.value = "";
  }

  const sorted = [...rows].sort((a, b) => {
    const k = sort.key;
    const va = k === "confidence" ? a.confidence : a[k];
    const vb = k === "confidence" ? b.confidence : b[k];
    if (typeof va === "number") return sort.asc ? va - vb : vb - va;
    return sort.asc
      ? String(va).localeCompare(String(vb), "fr")
      : String(vb).localeCompare(String(va), "fr");
  });

  function toggleSort(key) {
    setSort((s) => (s.key === key ? { key, asc: !s.asc } : { key, asc: true }));
  }

  const arrow = (key) => (sort.key === key ? (sort.asc ? " ▲" : " ▼") : "");

  return (
    <div className="page">
      <header className="hero">
        <h1>
          <span className="logo">VeriDoc</span> — Charger une facture
        </h1>
        <p className="sub">Dépose une facture (PDF, Word, Excel ou image) pour afficher les champs extraits.</p>
      </header>

      <section className="card">
        <div
          className={`dropzone ${dragOver ? "dropzone-over" : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={onDrop}
          onClick={() => inputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") inputRef.current?.click();
          }}
        >
          <div className="drop-icon">⇪</div>
          <div className="drop-title">Glisse ta facture ici</div>
          <div className="drop-hint">ou clique pour choisir un fichier</div>
          <div className="drop-types">PDF · DOCX · XLSX · JPG / PNG / TIFF / BMP / WEBP</div>
          <input
            ref={inputRef}
            type="file"
            accept={ACCEPT}
            hidden
            onChange={(e) => loadFile(e.target.files?.[0])}
          />
        </div>

        {file && (
          <div className="filebar">
            <div>
              <div className="file-name">{file.name}</div>
              <div className="file-meta">
                {file.type || "type inconnu"} · {fmtBytes(file.size)}
              </div>
            </div>
            <button className="btn-ghost" onClick={clearAll} type="button">
              Retirer
            </button>
          </div>
        )}
      </section>

      {file && (
        <section className="card">
          <div className="card-head">
            <h2>Champs extraits</h2>
            <span className="count">{rows.length} champ(s)</span>
          </div>

          {loading ? (
            <div className="loading">Lecture du document…</div>
          ) : (
            <>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th className="num" onClick={() => toggleSort("order")}>
                        #{arrow("order")}
                      </th>
                      <th onClick={() => toggleSort("name")}>Champ{arrow("name")}</th>
                      <th onClick={() => toggleSort("value")}>Valeur{arrow("value")}</th>
                      <th onClick={() => toggleSort("text")}>Texte source{arrow("text")}</th>
                      <th onClick={() => toggleSort("confidence")}>Confiance{arrow("confidence")}</th>
                      <th onClick={() => toggleSort("page")}>Page{arrow("page")}</th>
                      <th>Zone (x0, y0, x1, y1)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sorted.map((r) => (
                      <tr key={r.id}>
                        <td className="num">{r.order}</td>
                        <td>
                          <div className="fld">{FIELD_LABELS[r.name] || r.name}</div>
                          <div className="fld-code">{r.name}</div>
                        </td>
                        <td className="value">{r.value ?? "—"}</td>
                        <td className="muted">{r.text}</td>
                        <td>
                          <span className={confClass(r.confidence)}>{fmtConf(r.confidence)}</span>
                        </td>
                        <td className="num">{r.page}</td>
                        <td className="mono">{r.bbox.join(", ")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="note">
                ⚠️ Démonstration : les champs affichés sont un exemple fixe. L'extraction réelle (modèle v19)
                arrivera avec l'API.
              </p>
            </>
          )}
        </section>
      )}
    </div>
  );
}
