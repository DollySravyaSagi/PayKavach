package com.paykavach.demo

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

data class ScoreResult(
    val risk: Double,
    val action: String,
    val reasons: List<String>,
    val reportedOverride: Boolean
)

object PayKavachApi {
    private val client = OkHttpClient.Builder()
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(10, TimeUnit.SECONDS)
        .build()

    private val JSON_MEDIA = "application/json; charset=utf-8".toMediaType()

    suspend fun scorePayment(
        baseUrl: String,
        payer: String,
        payee: String,
        amount: Double,
        ptype: String,
        onCall: Boolean,
        callerSaved: Boolean,
        screenShare: Boolean,
        newPayee: Boolean,
        lang: String
    ): ScoreResult = withContext(Dispatchers.IO) {
        val bodyJson = JSONObject().apply {
            put("payer", payer)
            put("payee", payee)
            put("amount", amount)
            put("ptype", ptype)
            put("on_call", onCall)
            put("caller_saved", callerSaved)
            put("screen_share", screenShare)
            put("new_payee", newPayee)
            put("typing_hesitation_ms", if (onCall || screenShare) 3200 else 420)
            put("lang", lang)
        }

        val req = Request.Builder()
            .url("${baseUrl.trimEnd('/')}/score")
            .post(bodyJson.toString().toRequestBody(JSON_MEDIA))
            .build()

        client.newCall(req).execute().use { resp ->
            val raw = resp.body?.string() ?: "{}"
            val obj = JSONObject(raw)
            val arr = obj.optJSONArray("reasons") ?: JSONArray()
            val reasons = List(arr.length()) { i -> arr.getString(i) }
            ScoreResult(
                risk = obj.optDouble("risk", 0.0),
                action = obj.optString("action", "allow"),
                reasons = reasons,
                reportedOverride = obj.optBoolean("reported_override", false)
            )
        }
    }

    suspend fun traceLatestTheft(baseUrl: String): String = withContext(Dispatchers.IO) {
        val base = baseUrl.trimEnd('/')
        val ledgerReq = Request.Builder().url("$base/bank/ledger").get().build()
        val ledgerRaw = client.newCall(ledgerReq).execute().use { it.body?.string() ?: "[]" }
        val ledger = JSONArray(ledgerRaw)
        if (ledger.length() == 0) return@withContext "No theft found in ledger yet. Trigger Case 8 first."

        val theftUtr = ledger.getJSONObject(0).getString("utr")
        val traceBody = JSONObject().apply {
            put("theft_utr", theftUtr)
            put("case_id", "CASE8")
            put("apply_liens", true)
        }
        val traceReq = Request.Builder()
            .url("$base/trace")
            .post(traceBody.toString().toRequestBody(JSON_MEDIA))
            .build()

        client.newCall(traceReq).execute().use { resp ->
            val obj = JSONObject(resp.body?.string() ?: "{}")
            val summary = obj.optJSONObject("summary")
            if (summary != null) {
                "UTR $theftUtr traced!\nRecoverable frozen: ₹${summary.optDouble("recoverable")}\nCashed out: ₹${summary.optDouble("cashed_out")}"
            } else {
                obj.toString()
            }
        }
    }
}
