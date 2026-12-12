package com.paykavach.demo

import android.Manifest
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {

    private val permissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) { }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        permissionLauncher.launch(
            arrayOf(
                Manifest.permission.READ_PHONE_STATE,
                Manifest.permission.READ_CONTACTS
            )
        )

        setContent {
            MaterialTheme {
                PayKavachDemoScreen(
                    initialOnCall = ContextDetector.isOnActiveCall(this),
                    initialRemoteApp = ContextDetector.isRemoteAccessAppInstalled(this),
                    registerCallListener = { cb -> ContextDetector.registerCallListener(this, cb) }
                )
            }
        }
    }
}

@Composable
fun PayKavachDemoScreen(
    initialOnCall: Boolean,
    initialRemoteApp: Boolean,
    registerCallListener: ((Boolean) -> Unit) -> Any?
) {
    val scope = rememberCoroutineScope()
    var serverUrl by remember { mutableStateOf(BuildConfig.API_BASE_URL) }
    var payer by remember { mutableStateOf("priya@kavdemo") }
    var payee by remember { mutableStateOf("shop.ravi@kavdemo") }
    var amountText by remember { mutableStateOf("500") }
    var ptype by remember { mutableStateOf("pay") }
    var lang by remember { mutableStateOf("te") }

    var onCall by remember { mutableStateOf(initialOnCall) }
    var callerSaved by remember { mutableStateOf(true) }
    var screenShare by remember { mutableStateOf(initialRemoteApp) }
    var newPayee by remember { mutableStateOf(false) }

    var result by remember { mutableStateOf<ScoreResult?>(null) }
    var cooldownSec by remember { mutableIntStateOf(0) }
    var statusMessage by remember { mutableStateOf("Ready. Connect phone & laptop to the same hotspot.") }

    DisposableEffect(Unit) {
        val handle = registerCallListener { active -> onCall = active }
        onDispose { _ = handle }
    }

    LaunchedEffect(cooldownSec) {
        if (cooldownSec > 0) {
            delay(1000)
            cooldownSec -= 1
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        Text("PayKavach Demo UPI", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)

        OutlinedTextField(
            value = serverUrl,
            onValueChange = { serverUrl = it },
            label = { Text("Laptop API URL (use hotspot IP on real phone)") },
            modifier = Modifier.fillMaxWidth()
        )

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(selected = lang == "en", onClick = { lang = "en" }, label = { Text("English") })
            FilterChip(selected = lang == "te", onClick = { lang = "te" }, label = { Text("తెలుగు (Telugu)") })
            FilterChip(
                selected = payer == "amma@kavdemo",
                onClick = { payer = if (payer == "priya@kavdemo") "amma@kavdemo" else "priya@kavdemo" },
                label = { Text(if (payer == "amma@kavdemo") "Profile: Amma" else "Profile: Priya") }
            )
        }

        Text("Quick Case Presets", fontWeight = FontWeight.SemiBold)
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            OutlinedButton(onClick = {
                payee = "shop.ravi@kavdemo"; amountText = "500"; ptype = "pay"
                onCall = false; callerSaved = true; screenShare = false; newPayee = false
            }) { Text("Case 1") }
            OutlinedButton(onClick = {
                payee = "kyc-verify@kavdemo"; amountText = "24999"; ptype = "collect"
                onCall = true; callerSaved = false; screenShare = false; newPayee = true
            }) { Text("Case 3") }
            OutlinedButton(onClick = {
                payee = "support@kavdemo"; amountText = "15000"; ptype = "pay"
                onCall = true; callerSaved = false; screenShare = true; newPayee = true
            }) { Text("Case 4") }
            OutlinedButton(onClick = {
                payee = "refund.help@kavdemo"; amountText = "2000"; ptype = "pay"
                onCall = false; callerSaved = true; screenShare = false; newPayee = true
            }) { Text("Case 7") }
        }

        OutlinedTextField(value = payee, onValueChange = { payee = it }, label = { Text("Payee VPA") }, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(value = amountText, onValueChange = { amountText = it }, label = { Text("Amount (INR)") }, modifier = Modifier.fillMaxWidth())

        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            FilterChip(selected = onCall && !callerSaved, onClick = { onCall = !onCall; callerSaved = !onCall }, label = { Text("Unsaved Call") })
            FilterChip(selected = screenShare, onClick = { screenShare = !screenShare }, label = { Text("Screen-Share") })
            FilterChip(selected = ptype == "collect", onClick = { ptype = if (ptype == "collect") "pay" else "collect" }, label = { Text("Collect") })
        }

        Button(
            onClick = {
                scope.launch {
                    try {
                        val res = PayKavachApi.scorePayment(
                            baseUrl = serverUrl,
                            payer = payer,
                            payee = payee,
                            amount = amountText.toDoubleOrNull() ?: 500.0,
                            ptype = ptype,
                            onCall = onCall,
                            callerSaved = callerSaved,
                            screenShare = screenShare,
                            newPayee = newPayee,
                            lang = lang
                        )
                        result = res
                        cooldownSec = if (res.action == "pause") 30 else 0
                        statusMessage = "Scored in real time."
                    } catch (e: Exception) {
                        statusMessage = "API error: ${e.message}"
                    }
                }
            },
            modifier = Modifier.fillMaxWidth()
        ) {
            Text("Proceed to Pay ₹$amountText")
        }

        result?.let { r ->
            val bg = when (r.action) {
                "allow" -> Color(0xFF064E3B)
                "warn" -> Color(0xFF78350F)
                "pause" -> Color(0xFF7C2D12)
                else -> Color(0xFF7F1D1D)
            }
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(bg, shape = MaterialTheme.shapes.medium)
                    .padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                Text(
                    "Decision: ${r.action.uppercase()} (Risk ${(r.risk * 100).toInt()}%)",
                    color = Color.White,
                    fontWeight = FontWeight.Bold
                )
                r.reasons.forEach { reason ->
                    Text("• $reason", color = Color.White)
                }
                if (cooldownSec > 0) {
                    Text("Cooling-off timer: ${cooldownSec}s (Trusted contact notified)", color = Color(0xFFFDE68A), fontWeight = FontWeight.SemiBold)
                }
                if (r.action == "block") {
                    Text("1930 / NCRP complaint pre-filled & ready to submit.", color = Color(0xFFFECACA))
                }
            }
        }

        OutlinedButton(
            onClick = {
                scope.launch {
                    statusMessage = try {
                        PayKavachApi.traceLatestTheft(serverUrl)
                    } catch (e: Exception) {
                        "Trace error: ${e.message}"
                    }
                }
            },
            modifier = Modifier.fillMaxWidth()
        ) {
            Text("I Was Scammed — Trace & Freeze (Case 8)")
        }

        Text(statusMessage, style = MaterialTheme.typography.bodySmall, color = Color.Gray)
    }
}
