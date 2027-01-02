package com.neptunece.jogwheel

import android.annotation.SuppressLint
import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.system.Os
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
              body{margin:0;height:100vh;background:#071520;color:#e6eef4;font-family:system-ui,-apple-system,sans-serif;display:flex;align-items:center;justify-content:center;overflow:hidden}
              .jw-splash{position:fixed;inset:0;display:flex;align-items:center;justify-content:center;background:#071520}
              .jw-splash-glow{position:absolute;width:320px;height:320px;border-radius:50%;background:radial-gradient(circle,rgba(245,182,58,.18) 0%,rgba(245,182,58,0) 70%);filter:blur(18px);animation:jw-pulse 2.2s ease-in-out infinite}
              .jw-splash-inner{position:relative;display:flex;flex-direction:column;align-items:center;gap:14px}
              .jw-splash-disc{width:104px;height:104px;margin-bottom:4px;filter:drop-shadow(0 12px 26px rgba(0,0,0,.5));animation:jw-spin 1.8s linear infinite}
              .jw-splash-disc svg{width:100%;height:100%;display:block}
              .jw-splash-title{margin:0;font-size:26px;font-weight:800;letter-spacing:.4px;color:#fff}
              .jw-splash-bar{width:150px;height:4px;border-radius:99px;background:rgba(29,65,85,.7);overflow:hidden}
              .jw-splash-bar i{display:block;width:45%;height:100%;border-radius:99px;background:#F5B63A;animation:jw-slide 1.1s ease-in-out infinite}
              @keyframes jw-spin{to{transform:rotate(360deg)}}
              @keyframes jw-pulse{0%,100%{transform:scale(.92);opacity:.75}50%{transform:scale(1.08);opacity:1}}
              @keyframes jw-slide{0%{transform:translateX(-110%)}100%{transform:translateX(240%)}}
            </style></head><body>
              <div class="jw-splash" role="status" aria-live="polite" aria-label="Starting JogWheel">
                <div class="jw-splash-glow" aria-hidden="true"></div>
                <div class="jw-splash-inner">
                  <div class="jw-splash-disc" aria-hidden="true">
                    <svg viewBox="0 0 120 120">
                      <circle cx="60" cy="60" r="54" fill="#071520" stroke="#1D4155" stroke-width="2"/>
                      <circle cx="60" cy="60" r="44" fill="none" stroke="rgba(245,182,58,0.18)" stroke-width="1.5"/>
                      <circle cx="60" cy="60" r="36" fill="none" stroke="rgba(245,182,58,0.34)" stroke-width="2" stroke-dasharray="28 14"/>
                      <circle cx="60" cy="60" r="26" fill="none" stroke="#F5B63A" stroke-width="3" stroke-dasharray="46 118" stroke-linecap="round"/>
                      <circle cx="60" cy="60" r="11" fill="#F5B63A"/>
                      <circle cx="60" cy="60" r="4.5" fill="#071520"/>
                      <line x1="60" y1="16" x2="60" y2="30" stroke="#F5B63A" stroke-width="3" stroke-linecap="round"/>
                    </svg>
                  </div>
                  <h1 class="jw-splash-title">JogWheel</h1>
                  <div class="jw-splash-bar" aria-hidden="true"><i></i></div>
                </div>
              </div>
            </body></html>
        """.trimIndent()
        webView.loadDataWithBaseURL(null, splashHtml, "text/html", "utf-8", null)

        thread(start = true, isDaemon = true) {
            try {
                try {
                    Os.setenv("JOGWHEEL_FFMPEG", "${applicationInfo.nativeLibraryDir}/libffmpeg.so", true)
                } catch (_: Throwable) {}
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
