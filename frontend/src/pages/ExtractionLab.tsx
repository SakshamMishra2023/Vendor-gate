import { useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  FileCheck,
  FileText,
  FileUp,
  HelpCircle,
  Layers,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { extractLabDocument } from "../api/client";

export default function ExtractionLab() {
  const [file, setFile] = useState<File | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [result, setResult] = useState<any | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      setFile(e.target.files[0]);
      setResult(null);
      setError(null);
    }
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      setFile(e.dataTransfer.files[0]);
      setResult(null);
      setError(null);
    }
  };

  const handleAnalyze = async () => {
    if (!file) return;
    setAnalyzing(true);
    setError(null);
    try {
      const data = await extractLabDocument(file);
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Extraction analysis failed");
    } finally {
      setAnalyzing(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Privacy Notice Banner */}
      <div className="flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900 shadow-sm">
        <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
        <div>
          <b>Security &amp; Data Privacy Notice:</b> All documents dropped here run strictly through local regex token scanners, PyMuPDF text layers, and local offline ONNX / RapidOCR models first. Do not upload sensitive production secrets.
        </div>
      </div>

      {/* Upload Drag & Drop Area */}
      <div className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm space-y-4">
        <div>
          <h1 className="text-base font-bold text-slate-900">Extraction Lab (Tier A/B/C Inspector)</h1>
          <p className="mt-1 text-xs text-slate-500">
            Drop any PDF, PNG, or scan here to test layout-agnostic token scanning, native text-layer parsing, integrity detection (hidden/white text), and honest abstentions.
          </p>
        </div>

        <div
          onDragOver={(e) => e.preventDefault()}
          onDrop={handleDrop}
          className="flex flex-col items-center justify-center rounded-lg border-2 border-dashed border-slate-300 bg-slate-50 p-8 text-center transition-colors hover:border-slate-400"
        >
          <FileUp className="h-8 w-8 text-slate-400" />
          <div className="mt-2 text-xs font-medium text-slate-700">
            {file ? (
              <span className="font-bold text-indigo-600">{file.name} ({Math.round(file.size / 1024)} KB)</span>
            ) : (
              "Drag and drop any vendor document (PDF, PNG, JPG) or click to browse"
            )}
          </div>
          <input
            type="file"
            accept=".pdf,.png,.jpg,.jpeg"
            onChange={handleFileChange}
            className="mt-3 text-xs text-slate-500 file:mr-2 file:rounded file:border-0 file:bg-slate-200 file:px-2.5 file:py-1 file:text-xs file:font-semibold file:text-slate-700 hover:file:bg-slate-300"
          />
        </div>

        {file && (
          <div className="flex justify-end">
            <button
              type="button"
              onClick={handleAnalyze}
              disabled={analyzing}
              className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-slate-800 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {analyzing ? "Analyzing Ladder..." : "Analyze Document"}
            </button>
          </div>
        )}
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-800">
          <AlertCircle className="h-4 w-4 shrink-0 text-red-600" />
          <span>{error}</span>
        </div>
      )}

      {/* Analysis Results View */}
      {result && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Left: Summary & Integrity Flags */}
          <div className="space-y-4 lg:col-span-4">
            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm space-y-3">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Document Classification
              </h2>

              <div className="rounded-md border border-indigo-200 bg-indigo-50 p-3 text-center">
                <div className="font-mono text-sm font-bold text-indigo-950">
                  {result.detected_type}
                </div>
                <div className="mt-1 text-xs text-indigo-700">
                  Confidence: {Math.round(result.confidence * 100)}%
                </div>
              </div>

              <div className="space-y-1.5 text-xs text-slate-600">
                <div className="flex justify-between">
                  <span>Native Text Layer:</span>
                  <span className="font-semibold text-slate-800">
                    {result.has_native_text_layer ? "YES (Tier A)" : "NO (Scanned / OCR)"}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span>Raw Text Length:</span>
                  <span className="font-mono">{result.raw_text_length} chars</span>
                </div>
              </div>
            </div>

            {/* Integrity Flags */}
            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm space-y-2">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Document Integrity Probes
              </h2>
              {result.integrity_flags.length === 0 ? (
                <div className="flex items-center gap-2 rounded bg-emerald-50 p-2.5 text-xs text-emerald-800 border border-emerald-200">
                  <ShieldCheck className="h-4 w-4 shrink-0 text-emerald-600" />
                  <span>No prompt injection, hidden text, or anomalies detected.</span>
                </div>
              ) : (
                result.integrity_flags.map((flag: any, i: number) => (
                  <div key={i} className="rounded bg-red-50 p-2.5 text-xs text-red-900 border border-red-200">
                    <div className="flex items-center gap-1.5 font-bold">
                      <ShieldAlert className="h-3.5 w-3.5 text-red-600" />
                      <span>{flag.code}</span>
                    </div>
                    <div className="mt-1 text-[11px] text-red-800">{flag.detail}</div>
                  </div>
                ))
              )}
            </div>

            {/* Abstentions */}
            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm space-y-2">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Honest Abstentions ("Not Guessed")
              </h2>
              {result.abstentions.length === 0 ? (
                <div className="text-xs text-slate-500">All standard statutory fields extracted.</div>
              ) : (
                <div className="space-y-1 text-xs">
                  {result.abstentions.map((abs: string, i: number) => (
                    <div key={i} className="flex items-center gap-1.5 text-slate-600">
                      <HelpCircle className="h-3.5 w-3.5 text-slate-400" />
                      <span className="font-mono">{abs}</span>
                    </div>
                  ))}
                  <p className="mt-2 text-[11px] text-slate-400 italic">
                    VendorGate strictly abstains on unverified or missing fields rather than hallucinating plausible values.
                  </p>
                </div>
              )}
            </div>
          </div>

          {/* Right: Extracted Fields & Token Scans */}
          <div className="space-y-4 lg:col-span-8">
            <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm space-y-3">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Extracted Fields &amp; Extraction Tier
              </h2>

              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-xs">
                  <thead className="bg-slate-50 font-semibold text-slate-600">
                    <tr>
                      <th className="px-3 py-2 text-left">Field</th>
                      <th className="px-3 py-2 text-left">Extracted Value</th>
                      <th className="px-3 py-2 text-left">Tier</th>
                      <th className="px-3 py-2 text-left">Confidence</th>
                      <th className="px-3 py-2 text-left">Evidence Snippet</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {Object.entries(result.extracted_fields).map(([k, v]: [string, any], i) => (
                      <tr key={i} className="hover:bg-slate-50">
                        <td className="px-3 py-2.5 font-medium text-slate-800">{k}</td>
                        <td className="px-3 py-2.5 font-mono text-slate-900 font-semibold">{v.value}</td>
                        <td className="px-3 py-2.5">
                          <span className="rounded bg-indigo-50 px-2 py-0.5 text-[10px] font-bold text-indigo-700">
                            {v.tier === "A" ? "Tier A (Text)" : v.tier === "B" ? "Tier B (Vision)" : "Tier C (OCR)"}
                          </span>
                        </td>
                        <td className="px-3 py-2.5 font-mono text-slate-600">
                          {Math.round(v.confidence * 100)}%
                        </td>
                        <td className="px-3 py-2.5 text-slate-500 text-[11px] font-mono">{v.snippet || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Token Scan Self-Verifying Identifiers */}
            {result.token_scan_matches && result.token_scan_matches.length > 0 && (
              <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm space-y-2">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Checksum-Verified Identifier Tokens Detected
                </h2>
                <div className="flex flex-wrap gap-2 text-xs">
                  {result.token_scan_matches.map((tok: any, i: number) => (
                    <div key={i} className="rounded border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-emerald-900">
                      <span className="font-bold">{tok.scheme}: </span>
                      <span className="font-mono">{tok.token}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
