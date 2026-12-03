import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import type { AlertPreview, AlertTimeframe } from "../../api/types";
import { BadgeChip } from "../../components/QualityBadges";
import { buildCondition, DEFAULT_INPUTS, describeCondition, TEMPLATES, templateById, type Direction, type Mode, type TemplateInputs } from "../../lib/alertTemplates";
import { fmtDate } from "../../lib/format";
import { useAsync } from "../../lib/useAsync";
import { useUi } from "../../state/workspace";

/** New-alert dialog: pick a template, see it in plain words, test it against the last 60 days, then create. */
export function AlertDialog({ investmentId }: { investmentId: string }) {
  const { closeAlertDialog, bumpAlerts, toast } = useUi();
  const [templateId, setTemplateId] = useState(TEMPLATES[0].id);
  const [inputs, setInputs] = useState<TemplateInputs>({ ...DEFAULT_INPUTS });
  const [allowStale, setAllowStale] = useState(false);
  const [timeframe, setTimeframe] = useState<AlertTimeframe>("D");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<AlertPreview | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);

  const info = useAsync(() => api.investment(investmentId), [investmentId]);
  const ticker = info.data?.identifiers.find((x) => x.scheme === "TICKER" && !x.valid_to)?.value ?? "";
  const t = templateById(templateId);
  const type = info.data?.type;
  const isFund = type === "FUND";
  const isFx = type === "FX";
  const weeklyOk = !!type && !isFund && !isFx;           // weekly bars exist for listed instruments only
  const tf: AlertTimeframe = weeklyOk ? timeframe : "D";
  const unit = tf === "W" ? "weeks" : isFund ? "NAVs" : "sessions";
  const built = useMemo(() => buildCondition(templateId, inputs), [templateId, inputs]);
  const resetPreview = () => { setPreview(null); setPreviewError(null); };
  const set = <K extends keyof TemplateInputs>(k: K, v: TemplateInputs[K]) => { setInputs((p) => ({ ...p, [k]: v })); setPreview(null); setPreviewError(null); };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") closeAlertDialog(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [closeAlertDialog]);

  const pick = (id: string) => {
    setTemplateId(id);
    setInputs({ ...DEFAULT_INPUTS, ...templateById(id).defaults, direction: inputs.direction });
    setPreview(null);
    setPreviewError(null);
  };

  const runPreview = async () => {
    if (!built.condition) return;
    setBusy(true);
    setPreviewError(null);
    try { setPreview(await api.previewAlert(investmentId, built.condition, tf)); }
    catch (e) { setPreview(null); setPreviewError(e instanceof Error ? e.message : "Preview failed"); }
    finally { setBusy(false); }
  };

  const create = async () => {
    if (!built.condition) return;
    setBusy(true);
    try {
      await api.createAlert({ investment_id: investmentId, condition: built.condition, name: name.trim() || undefined, allow_stale: allowStale, timeframe: tf });
      toast(tf === "W" ? "Alert created. It starts from the next completed week." : isFund ? "Alert created. It starts from the next NAV." : "Alert created. It starts from the next completed bar.", "ok");
      bumpAlerts();
      closeAlertDialog();
    } catch (e) {
      toast(e instanceof Error ? e.message : "Could not create the alert", "bad");
    } finally { setBusy(false); }
  };

  const sentence = built.condition ? describeCondition(built.condition) : null;
  return (
    <div className="palette-backdrop" onMouseDown={closeAlertDialog}>
      <div className="dialog" role="dialog" aria-label="New alert" onMouseDown={(e) => e.stopPropagation()}>
        <h2>New alert for <span className="sym">{ticker}</span> <span className="nm">{info.data?.fs_name ?? ""}</span></h2>

        <label className="field">
          <span>What to watch</span>
          <select value={templateId} onChange={(e) => pick(e.target.value)} aria-label="Alert type">
            {TEMPLATES.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
          </select>
          <small>{t.hint}</small>
        </label>

        {weeklyOk && (
          <label className="field">
            <span>Check on</span>
            <select value={timeframe} onChange={(e) => { setTimeframe(e.target.value as AlertTimeframe); resetPreview(); }} aria-label="Check on">
              <option value="D">Daily bars</option>
              <option value="W">Weekly bars (completed weeks only)</option>
            </select>
            {tf === "W" && <small>Checked once a week, after the week closes. Price levels and averages use weekly closes.</small>}
          </label>
        )}
        {isFund && (
          <div className="sub" role="note">
            A managed fund is checked each time a new unit price (NAV) is imported. It stays silent if the latest NAV is older than this fund&apos;s own
            limit, and it only offers price, averages, RSI and MACD.
          </div>
        )}
        {isFx && <div className="sub" role="note">An FX pair is checked on its daily rate. It only offers price, averages, RSI and MACD.</div>}

        <div className="field-row">
          <label className="field">
            <span>Direction</span>
            <select value={inputs.direction} onChange={(e) => set("direction", e.target.value as Direction)} aria-label="Direction">
              <option value="above">Above</option>
              <option value="below">Below</option>
            </select>
          </label>
          {t.fields.includes("ma") && (
            <label className="field">
              <span>Average</span>
              <select value={inputs.ma} onChange={(e) => set("ma", e.target.value as "sma" | "ema")} aria-label="Average type">
                <option value="sma">Simple (SMA)</option>
                <option value="ema">Exponential (EMA)</option>
              </select>
            </label>
          )}
          {t.fields.includes("period") && (
            <label className="field">
              <span>{t.id === "rsi" ? "RSI period" : "Period"}</span>
              <input inputMode="numeric" value={inputs.period} onChange={(e) => set("period", e.target.value)} aria-label="Period" />
            </label>
          )}
          {t.fields.includes("fast") && (
            <label className="field"><span>Fast</span>
              <input inputMode="numeric" value={inputs.fast} onChange={(e) => set("fast", e.target.value)} aria-label="Fast period" /></label>
          )}
          {t.fields.includes("slow") && (
            <label className="field"><span>Slow</span>
              <input inputMode="numeric" value={inputs.slow} onChange={(e) => set("slow", e.target.value)} aria-label="Slow period" /></label>
          )}
          {t.fields.includes("value") && (
            <label className="field">
              <span>{t.id === "rsi" ? "RSI level" : `Price (${info.data?.currency ?? ""})`}</span>
              <input inputMode="decimal" value={inputs.value} onChange={(e) => set("value", e.target.value)} aria-label="Level" placeholder={t.id === "rsi" ? "70" : "e.g. 30.00"} />
            </label>
          )}
        </div>

        {t.allowsState && (
          <fieldset className="radios">
            <legend>When to alert</legend>
            {(["crosses", "is"] as Mode[]).map((m) => (
              <label key={m}>
                <input type="radio" name="mode" checked={inputs.mode === m} onChange={() => set("mode", m)} />
                {m === "crosses" ? "Once, when it crosses (recommended)" : "Every day while it stays there"}
              </label>
            ))}
          </fieldset>
        )}

        <div className="sentence" aria-live="polite">
          {sentence ? <>Alert me when <strong>{sentence}</strong>.</> : <span className="bad">{built.error}</span>}
        </div>

        <label className="field">
          <span>Name (optional)</span>
          <input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} aria-label="Alert name" placeholder={sentence ?? ""} />
        </label>

        <label className="check">
          <input type="checkbox" checked={allowStale} onChange={(e) => setAllowStale(e.target.checked)} />
          <span>Still alert when the data is stale <em className="bad">(not recommended)</em></span>
        </label>
        {allowStale && (
          <div className="inline-error block" role="note">
            By default an alert stays silent when the latest price is out of date, so you are never told something about old data.
            Turning this on removes that protection for this alert.
          </div>
        )}

        <div className="preview">
          <button onClick={runPreview} disabled={!built.condition || busy}>Test against recent history</button>
          {previewError && <span className="bad">{previewError}</span>}
          {preview && (
            <div className="preview-result" role="status" aria-label="Preview">
              <strong>
                {preview.fires.length === 0 ? "Would not have fired" : `Would have fired ${preview.fires.length} time${preview.fires.length === 1 ? "" : "s"}`}
              </strong>{" "}
              in the last {preview.bars_considered} {unit} ({preview.bars_evaluated} could be checked).
              {preview.fires.length > 0 && (
                <ul>{preview.fires.slice(-6).map((f) => <li key={f.bar}>{fmtDate(f.bar)}: value {f.value.toPrecision(4)}</li>)}</ul>
              )}
              {Object.entries(preview.skipped).map(([k, n]) => <div key={k} className="sub">{n} {tf === "W" ? "week(s)" : isFund ? "NAV(s)" : "session(s)"} skipped: {k.replace("_", " ")}</div>)}
              {preview.stale && <BadgeChip badge={{ id: "stale", label: "Data is stale right now", tone: "bad", title: preview.stale_reason ?? "" }} />}
              <div className="sub">A new alert only looks at bars after it is created, so it will not report this history again.</div>
            </div>
          )}
        </div>

        <div className="dialog-actions">
          <button onClick={closeAlertDialog}>Cancel</button>
          <button className="on" onClick={create} disabled={!built.condition || busy}>Create alert</button>
        </div>
      </div>
    </div>
  );
}
