import { useRef, useState } from "react";

const ACCEPT = ".pdf,.docx,.xlsx,.jpg,.jpeg,.png,.tif,.tiff,.bmp,.webp";
const MAX_BYTES = 25 * 1024 * 1024;

const FIELD_LABELS = {
  VENDOR_NAME: "Fournisseur",
  VENDOR_ADDRESS: "Adresse fournisseur",
  CUSTOMER_NAME: "Client",
  CUSTOMER_ADDRESS: "Adresse client",
  INVOICE_NUMBER: "N° facture",
  DATE: "Date d'émission",
  DUE_DATE: "Échéance",
  SUBTOTAL: "Total HT",
  TAX: "TVA",
  TOTAL: "Total TTC",
  CURRENCY: "Devise",
  ITEM_DESC: "Désignation",
  ITEM_QTY: "Quantité",
  ITEM_UNIT_PRICE: "Prix unitaire",
  ITEM_PRICE: "Montant ligne",
};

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
  const [meta, setMeta] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [sort, setSort] = useState({ key: "order", asc: true });

  const [mode, setMode] = useState("auto");

  async function loadFile(f, selected = mode) {
    if (!f || loading) return;
    setFile(f);
    setRows([]);
    setMeta(null);
    setError("");
    if (f.size > MAX_BYTES) {
      setError("Fichier trop volumineux (max 25 Mo).");
      return;
    }
    setLoading(true);
    try {
      const params = new URLSearchParams({ filename: f.name, model: selected });
      const res = await fetch(`/api/extract?${params}`, {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: f,
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(body.detail || `Erreur serveur (${res.status})`);
      setRows((body.fields || []).map((r, i) => ({ ...r, id: `${r.name}-${i}`, order: i + 1 })));
      setMeta({ kind: body.kind, model: body.model, verdict: body.verdict, checks: body.checks || [] });
    } catch (e) {
      setError(
        e instanceof TypeError
          ? "Serveur d'extraction injoignable (lancer l'API sur le port 8000)."
          : e.message,
      );
    } finally {
      setLoading(false);
    }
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
    setMeta(null);
    setError("");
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

  const reviewChecks = meta?.checks?.filter((c) => c.status !== "ok") || [];

  return (
    <div className="page">
      <header className="hero">
        <h1>
          <span className="logo">VeriDoc</span> — Charger une facture
        </h1>
        <p className="sub">Dépose une facture (PDF, Word, Excel ou image) pour afficher les champs extraits.</p>
      </header>

      <section className="card">
        <label className="model-choice">
          Modèle d’extraction
          <select value={mode} disabled={loading} onChange={(e) => {
            const selected = e.target.value;
            setMode(selected);
            if (file) loadFile(file, selected);
          }}>
            <option value="auto">Automatique selon le format</option>
            <option value="v19">v19 · Généraliste</option>
          </select>
          {file && <small>Changer de modèle relance l’extraction.</small>}
        </label>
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
            disabled={loading}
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
            <button className="btn-ghost" onClick={clearAll} type="button" disabled={loading}>
              Retirer
            </button>
          </div>
        )}

        {error && <div className="error">{error}</div>}
      </section>

      {file && (
        <section className="card">
          <div className="card-head">
            <h2>Champs extraits</h2>
            <div className="badges">
              {meta && <span className="count">{meta.kind}</span>}
              {meta?.model && <span className="count">{meta.model}</span>}
              {meta && (
                <span className={`verdict ${meta.verdict === "accept" ? "v-ok" : "v-review"}`}>
                  {meta.verdict === "accept" ? "Acceptée" : "À relire"}
                </span>
              )}
              {!loading && !error && <span className="count">{rows.length} champ(s)</span>}
            </div>
          </div>

          {loading ? (
            <div className="loading">Extraction en cours… (peut prendre quelques secondes)</div>
          ) : rows.length > 0 ? (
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
                          {r.review_reason === "libellé" ? (
                            <span className="conf conf-mid">D’après le libellé</span>
                          ) : (
                            <span className={confClass(r.confidence)}>{fmtConf(r.confidence)}</span>
                          )}
                          {r.review_reason && <div className="fld-code">À confirmer · {r.review_reason}</div>}
                        </td>
                        <td className="num">{r.page}</td>
                        <td className="mono">{r.bbox.join(", ")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {reviewChecks.length > 0 && (
                <div className="checks">
                  <div className="checks-title">Points à vérifier</div>
                  <ul>
                    {reviewChecks.map((c, i) => (
                      <li key={i}>
                        <span className={`chk chk-${c.status}`}>{c.status}</span> {c.detail || c.rule}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          ) : (
            !error && <div className="loading">Aucun champ détecté.</div>
          )}
        </section>
      )}
    </div>
  );
}
