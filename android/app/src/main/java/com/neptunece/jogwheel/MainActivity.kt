package com.neptunece.jogwheel

import android.annotation.SuppressLint
import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.appcompat.app.AppCompatActivity
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

class MainActivity : AppCompatActivity() {
    private lateinit var webView: WebView
    @Volatile private var startupError: String? = null

    private fun showError(msg: String) {
        runOnUiThread {
            val escaped = msg
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            val html = "<html><body style='background:#081822;color:#f5b63a;font-family:monospace;padding:16px;white-space:pre-wrap;font-size:13px;'>" +
                "<h3 style='color:#fff;margin-top:0'>JogWheel failed to start</h3>$escaped</body></html>"
            webView.loadDataWithBaseURL(null, html, "text/html", "utf-8", null)
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val perm = if (Build.VERSION.SDK_INT >= 33) {
            Manifest.permission.READ_MEDIA_AUDIO
        } else {
            Manifest.permission.READ_EXTERNAL_STORAGE
        }
        if (checkSelfPermission(perm) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(perm), 1001)
        }

        webView = WebView(this)
        webView.settings.javaScriptEnabled = true
        webView.settings.domStorageEnabled = true
        webView.settings.mediaPlaybackRequiresUserGesture = false
        webView.webViewClient = WebViewClient()
        setContentView(webView)

        val splashHtml = """
            <!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
            <style>
              body{margin:0;height:100vh;background:#081822;color:#e6eef4;font-family:system-ui,-apple-system,sans-serif;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px;overflow:hidden}
              .glow{position:absolute;width:240px;height:240px;border-radius:50%;background:radial-gradient(circle,rgba(245,182,58,.2) 0%,rgba(245,182,58,0) 70%);animation:pulse 2s ease-in-out infinite}
              .disc{position:relative;width:96px;height:96px;animation:spin 1.6s linear infinite;filter:drop-shadow(0 12px 24px rgba(0,0,0,.45))}
              .title{position:relative;font-size:20px;font-weight:700;letter-spacing:.3px;color:#fff}
              .sub{position:relative;font-size:13px;color:#8aa4b6}
              @keyframes spin{to{transform:rotate(360deg)}}
              @keyframes pulse{0%,100%{transform:scale(.92);opacity:.75}50%{transform:scale(1.08);opacity:1}}
            </style></head><body>
              <div class="glow"></div>
              <svg class="disc" viewBox="0 0 108 108" xmlns="http://www.w3.org/2000/svg">
                <circle cx="54" cy="54" r="44" fill="#0d2230" stroke="#f5b63a" stroke-width="5"/>
                <circle cx="54" cy="54" r="18" fill="#f5b63a"/>
                <circle cx="54" cy="54" r="6" fill="#081822"/>
                <circle cx="80" cy="54" r="4" fill="#f5b63a"/>
              </svg>
              <div class="title">JogWheel</div>
              <div class="sub">Warming up audio engine...</div>
            </body></html>
        """.trimIndent()
        webView.loadDataWithBaseURL(null, splashHtml, "text/html", "utf-8", null)

        thread(start = true, isDaemon = true) {
            try {
                if (!Python.isStarted()) {
                    Python.start(AndroidPlatform(this))
                }
                val py = Python.getInstance()
                val mod = py.getModule("jogwheel.server")
                mod.callAttr("serve", 8765, false)
            } catch (e: Throwable) {
                startupError = e.stackTraceToString()
                showError(startupError!!)
            }
        }

        thread(start = true, isDaemon = true) {
            val deadline = System.currentTimeMillis() + 15000L
            while (System.currentTimeMillis() < deadline) {
                if (startupError != null) return@thread
                try {
                    val conn = URL("http://127.0.0.1:8765/").openConnection() as HttpURLConnection
                    conn.connectTimeout = 500
                    conn.readTimeout = 500
                    conn.requestMethod = "GET"
                    val code = conn.responseCode
                    conn.disconnect()
                    if (code in 200..499) {
                        runOnUiThread { webView.loadUrl("http://127.0.0.1:8765/") }
                        return@thread
                    }
                } catch (_: Exception) {
                    Thread.sleep(300)
                }
            }
            if (startupError == null) {
                showError("Timed out waiting for http://127.0.0.1:8765/ to respond.")
            }
        }
    }

    override fun onBackPressed() {
        if (this::webView.isInitialized && webView.canGoBack()) {
            webView.goBack()
        } else {
            super.onBackPressed()
        }
    }
}
