import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  FileCheck,
  FileText,
  FileUp,
  Lock,
  Send,
  ShieldCheck,
} from "lucide-react";

export default function VendorReply() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") || "demo_token_VG-2026";

  const [vendorName, setVendorName] = useState("Kaveri Precision Tooling Private Limited");
  const [caseId, setCaseId] = useState("VG-2026-DEMO");
  const [requestedDoc, setRequestedDoc] = useState("bank_letter");
  const [instruction, setInstruction] = useState(
    "Please provide an updated bank confirmation letter or statement issued within the last 90 days with clear account holder name."
  );

  const [dateField, setDateField] = useState("2026-11-20");
  const [uploadedFile, setUploadedFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [responseResult, setResponseResult] = useState<any | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setResponseResult(null);

    try {
      const formData = new FormData();
      formData.append("token", token);
      formData.append(
        "payload",
        JSON.stringify({
          entity: {
            legal_name: vendorName,
            country: "IN",
          },
          bank: {
            issue_date: dateField,
          },
        })
      );
      if (uploadedFile) {
        formData.append("files", uploadedFile);
      }

      const res = await fetch("/api/vendor/reply", {
        method: "POST",
        body: formData,
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Submission failed" }));
        throw new Error(err.detail || "Submission failed");
      }

      const data = await res.json();
      setResponseResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit vendor response");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-5">
      {/* Vendor Portal Header */}
      <div className="rounded-lg border border-slate-200 bg-white p-6 shadow-sm text-center">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-indigo-50 text-indigo-600">
          <FileCheck className="h-6 w-6" />
        </div>
        <h1 className="mt-3 text-lg font-bold text-slate-900">Vendor Onboarding Information Request</h1>
        <p className="mt-1 text-xs text-slate-500">
          Secure, cryptographic magic-link response portal. No login or password required.
        </p>
        <div className="mt-2 inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-700">
          <Lock className="h-3 w-3 text-slate-500" />
          <span>Signed Token: </span>
          <span className="font-mono text-[11px]">{token.slice(0, 16)}…</span>
        </div>
      </div>

      {/* Requested Remediations Notice */}
      <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 shadow-sm">
        <div className="flex items-start gap-3">
          <AlertTriangle className="h-5 w-5 shrink-0 text-amber-600" />
          <div className="text-xs">
            <div className="font-bold text-amber-900">Action Required to Complete Approval</div>
            <p className="mt-1 text-amber-800">{instruction}</p>
            <div className="mt-2 font-mono text-[11px] text-amber-700">
              Target Document Slot: <b>{requestedDoc}</b>
            </div>
          </div>
        </div>
      </div>

      {/* Submission Form */}
      <form onSubmit={handleSubmit} className="rounded-lg border border-slate-200 bg-white p-6 shadow-sm space-y-4 text-xs">
        <div>
          <label className="block font-semibold text-slate-700">Vendor Legal Name:</label>
          <input
            type="text"
            value={vendorName}
            onChange={(e) => setVendorName(e.target.value)}
            className="mt-1 w-full rounded border border-slate-300 p-2 text-slate-900"
            required
          />
        </div>

        <div>
          <label className="block font-semibold text-slate-700">Document Issue Date:</label>
          <input
            type="date"
            value={dateField}
            onChange={(e) => setDateField(e.target.value)}
            className="mt-1 w-full rounded border border-slate-300 p-2 text-slate-900"
            required
          />
        </div>

        <div>
          <label className="block font-semibold text-slate-700">
            Upload Updated Supporting Document:
          </label>
          <div className="mt-1 flex items-center justify-center rounded-lg border-2 border-dashed border-slate-300 bg-slate-50 p-6 text-center">
            <input
              type="file"
              accept=".pdf,.png,.jpg"
              onChange={(e) => e.target.files && setUploadedFile(e.target.files[0])}
              className="text-xs text-slate-500 file:mr-2 file:rounded file:border-0 file:bg-slate-200 file:px-2.5 file:py-1 file:text-xs file:font-semibold file:text-slate-700 hover:file:bg-slate-300"
            />
          </div>
          {uploadedFile && (
            <div className="mt-1.5 text-[11px] text-emerald-600 font-medium">
              Selected: {uploadedFile.name} ({Math.round(uploadedFile.size / 1024)} KB)
            </div>
          )}
        </div>

        <button
          type="submit"
          disabled={submitting}
          className="flex w-full items-center justify-center gap-1.5 rounded-md bg-slate-900 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-slate-800 disabled:opacity-50"
        >
          <Send className="h-3.5 w-3.5" />
          {submitting ? "Submitting and Recomputing..." : "Submit Updated Information"}
        </button>
      </form>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-800 flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0 text-red-600" />
          <span>{error}</span>
        </div>
      )}

      {/* Response Confirmation / Delta Outcome */}
      {responseResult && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-5 shadow-sm text-xs text-emerald-900 space-y-2">
          <div className="flex items-center gap-2 font-bold text-emerald-800 text-sm">
            <CheckCircle2 className="h-5 w-5 text-emerald-600" />
            <span>Resubmission Processed by Delta Engine</span>
          </div>
          <p>
            Your updated information has been ingested and cryptographically linked to the case audit chain.
          </p>
          <div className="mt-3 rounded border border-emerald-200 bg-white p-3 font-mono text-[11px] space-y-1">
            <div>Status: <b>{responseResult.status || "PROCESSING"}</b></div>
            <div>Case ID: {responseResult.case_id}</div>
            <div>Submission Version: v{responseResult.version || 2}</div>
          </div>
        </div>
      )}
    </div>
  );
}
