// aadharuploader.jsx
import React, { useState, useEffect } from "react";
import { motion } from "framer-motion";
import { Upload, Loader2 } from "lucide-react";

/**
 * AadhaarUploader - single-request flow to POST /api/verify-upload
 *
 * Requirements:
 * - Backend endpoint: POST http://localhost:8082/api/verify-upload
 *   accepts multipart form fields: "front" (file) and "back" (file)
 */

export default function AadhaarUploader() {
  const [frontFile, setFrontFile] = useState(null);
  const [backFile, setBackFile] = useState(null);
  const [frontPreview, setFrontPreview] = useState(null);
  const [backPreview, setBackPreview] = useState(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  // Update object URLs for previews and cleanup on change
  useEffect(() => {
    if (!frontFile) {
      setFrontPreview(null);
      return;
    }
    const url = URL.createObjectURL(frontFile);
    setFrontPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [frontFile]);

  useEffect(() => {
    if (!backFile) {
      setBackPreview(null);
      return;
    }
    const url = URL.createObjectURL(backFile);
    setBackPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [backFile]);

  const API_BASE = "http://localhost:8082"; // update if your backend runs elsewhere

  const onFrontChange = (e) => {
    setResult(null);
    setError("");
    const f = e.target.files && e.target.files[0];
    setFrontFile(f || null);
  };

  const onBackChange = (e) => {
    setResult(null);
    setError("");
    const f = e.target.files && e.target.files[0];
    setBackFile(f || null);
  };

  const handleVerify = async () => {
    setError("");
    setResult(null);

    if (!frontFile || !backFile) {
      setError("⚠ Please upload both front and back images.");
      return;
    }

    const fd = new FormData();
    fd.append("front", frontFile);
    fd.append("back", backFile);

    setLoading(true);

    try {
      const res = await fetch(`${API_BASE}/api/verify-upload`, {
        method: "POST",
        body: fd,
      });

      // handle non-OK responses and try to parse JSON error payloads
      if (!res.ok) {
        let detail = `${res.status} ${res.statusText}`;
        try {
          const j = await res.json();
          // common FastAPI shape: { "detail": "error message" }
          if (j && (j.detail || j.error)) detail = j.detail || j.error;
        } catch (e) {
          // not JSON — ignore
        }
        throw new Error(detail);
      }

      const json = await res.json();
      setResult(json);

      // scroll to result area so user sees it
      setTimeout(() => {
        window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
      }, 150);

    } catch (err) {
      console.error("Verify error:", err);
      setError(`❌ ${err.message || "Backend unreachable or error occurred."}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col items-center justify-start p-10 
      bg-gradient-to-br from-indigo-200 via-blue-100 to-indigo-50">

      <div className="w-full max-w-2xl bg-white/90 backdrop-blur-xl rounded-3xl shadow-2xl p-8 border">
        <h1 className="text-4xl font-bold mb-6 text-center text-gray-900">Aadhaar Verification</h1>

        <div className="grid md:grid-cols-2 gap-6 mb-4">
          {/* FRONT */}
          <motion.div
            whileHover={{ scale: 1.01 }}
            className="p-5 border-2 border-dashed rounded-2xl text-center bg-gray-50 hover:border-blue-500 transition"
          >
            <Upload className="mx-auto mb-2 text-blue-600" size={32} />
            <p className="font-semibold text-gray-700 mb-2">Upload Front Side</p>
            <input type="file" accept="image/*" onChange={onFrontChange} className="mx-auto" />
            {frontFile && <div className="mt-3 text-sm text-gray-600">{frontFile.name}</div>}
            {frontPreview && (
              <img src={frontPreview} alt="front preview" className="mx-auto mt-3 w-40 h-28 object-contain rounded-md shadow-sm" />
            )}
          </motion.div>

          {/* BACK */}
          <motion.div
            whileHover={{ scale: 1.01 }}
            className="p-5 border-2 border-dashed rounded-2xl text-center bg-gray-50 hover:border-indigo-500 transition"
          >
            <Upload className="mx-auto mb-2 text-indigo-600" size={32} />
            <p className="font-semibold text-gray-700 mb-2">Upload Back Side (QR)</p>
            <input type="file" accept="image/*" onChange={onBackChange} className="mx-auto" />
            {backFile && <div className="mt-3 text-sm text-gray-600">{backFile.name}</div>}
            {backPreview && (
              <img src={backPreview} alt="back preview" className="mx-auto mt-3 w-40 h-28 object-contain rounded-md shadow-sm" />
            )}
          </motion.div>
        </div>

        <div className="flex gap-4">
          <button
            onClick={handleVerify}
            disabled={loading}
            className="flex-1 py-3 rounded-xl text-white font-semibold text-lg 
              bg-gradient-to-r from-blue-600 to-indigo-600 hover:opacity-90 
              disabled:opacity-50 transition flex items-center justify-center gap-3"
          >
            {loading ? <><Loader2 className="animate-spin" size={20} /> Verifying...</> : "Verify Aadhaar"}
          </button>

          <button
            onClick={() => {
              setFrontFile(null);
              setBackFile(null);
              setResult(null);
              setError("");
            }}
            className="py-3 px-4 rounded-xl text-gray-700 bg-gray-100 hover:bg-gray-200 transition"
            disabled={loading}
          >
            Reset
          </button>
        </div>

        {error && (
          <div className="mt-4 text-red-700 bg-red-100 p-3 rounded-lg font-medium">
            {error}
          </div>
        )}

        {/* Result */}
        {result && (
          <div className="mt-6 bg-white p-5 rounded-xl shadow-inner border">
            <h2 className="text-2xl font-bold mb-3 text-gray-900">Verification Result</h2>

            <div className="grid md:grid-cols-2 gap-4">
              <div>
                <h3 className="font-semibold">Summary</h3>
                <div className="mt-2 text-sm text-gray-700">
                  <div><strong>is_fake:</strong> {String(result.is_fake)}</div>
                  <div><strong>tamper_score:</strong> {result.tamper_score ?? "null"}</div>
                </div>
              </div>

              <div>
                <h3 className="font-semibold">Mismatches</h3>
                <div className="mt-2 text-sm text-gray-700">
                  {result.mismatches && Object.keys(result.mismatches).length > 0 ? (
                    <pre className="bg-gray-900 text-green-300 text-xs p-3 rounded">{JSON.stringify(result.mismatches, null, 2)}</pre>
                  ) : (
                    <div className="text-sm text-green-700 p-2">No mismatches detected.</div>
                  )}
                </div>
              </div>
            </div>

            {/* Full raw result for debugging */}
            <div className="mt-4">
              <h3 className="font-semibold mb-2">Full Response (debug)</h3>
              <pre className="bg-gray-900 text-green-300 text-xs p-3 rounded overflow-auto">{JSON.stringify(result, null, 2)}</pre>
            </div>
          </div>
        )}
      </div>

    </div>
  );
}
