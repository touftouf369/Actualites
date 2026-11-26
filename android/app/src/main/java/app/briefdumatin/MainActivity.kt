package app.briefdumatin

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.webkit.GeolocationPermissions
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

class MainActivity : Activity() {

    private lateinit var web: WebView
    private var pendingGeo: Pair<String, GeolocationPermissions.Callback>? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        web = WebView(this)
        setContentView(web)

        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            setGeolocationEnabled(true)
            cacheMode = WebSettings.LOAD_DEFAULT
        }
        web.addJavascriptInterface(Bridge(), "Android")
        web.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                val url = request.url
                if (url.toString().startsWith(BuildConfig.SITE_URL)) return false
                // Les articles sources s'ouvrent dans le navigateur
                runCatching { startActivity(Intent(Intent.ACTION_VIEW, url)) }
                return true
            }
        }
        web.webChromeClient = object : WebChromeClient() {
            override fun onGeolocationPermissionsShowPrompt(origin: String, callback: GeolocationPermissions.Callback) {
                if (checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED) {
                    callback.invoke(origin, true, false)
                } else {
                    pendingGeo = origin to callback
                    requestPermissions(arrayOf(Manifest.permission.ACCESS_COARSE_LOCATION), REQ_GEO)
                }
            }
        }
        web.loadUrl(BuildConfig.SITE_URL)

        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), REQ_NOTIF)
        }
        BriefScheduler.schedule(this)
    }

    override fun onResume() {
        super.onResume()
        checkForUpdate()
    }

    override fun onNewIntent(intent: Intent?) {
        super.onNewIntent(intent)
        web.reload() // ouverture depuis la notification : afficher le brief du jour
    }

    @Deprecated("Bouton retour : d'abord l'interface (réglages, jours précédents)")
    override fun onBackPressed() {
        web.evaluateJavascript("window.briefBack ? window.briefBack() : false") { handled ->
            if (handled != "true") {
                @Suppress("DEPRECATION")
                super.onBackPressed()
            }
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, results: IntArray) {
        if (requestCode == REQ_GEO) {
            val granted = results.firstOrNull() == PackageManager.PERMISSION_GRANTED
            pendingGeo?.let { (origin, cb) -> cb.invoke(origin, granted, false) }
            pendingGeo = null
        }
    }

    /** Vérifie (au plus deux fois par jour) si une nouvelle version de l'appli est publiée sur GitHub. */
    private fun checkForUpdate() {
        val prefs = getSharedPreferences("app", MODE_PRIVATE)
        val now = System.currentTimeMillis()
        if (now - prefs.getLong("lastUpdateCheck", 0) < 12 * 3600_000L) return
        prefs.edit().putLong("lastUpdateCheck", now).apply()
        thread {
            runCatching {
                val conn = URL(BuildConfig.RELEASES_API).openConnection() as HttpURLConnection
                conn.setRequestProperty("Accept", "application/vnd.github+json")
                conn.connectTimeout = 10_000
                conn.readTimeout = 10_000
                val json = JSONObject(conn.inputStream.bufferedReader().use { it.readText() })
                val latest = json.getString("tag_name").removePrefix("v").toInt()
                val assets = json.getJSONArray("assets")
                if (latest > BuildConfig.VERSION_CODE && assets.length() > 0) {
                    val apk = assets.getJSONObject(0).getString("browser_download_url")
                    runOnUiThread {
                        if (isFinishing) return@runOnUiThread
                        AlertDialog.Builder(this)
                            .setTitle("Nouvelle version disponible")
                            .setMessage("Une mise à jour de Brief du Matin est prête. Télécharger et installer ?")
                            .setPositiveButton("Mettre à jour") { _, _ ->
                                startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(apk)))
                            }
                            .setNegativeButton("Plus tard", null)
                            .show()
                    }
                }
            }
        }
    }

    /** Pont appelé depuis l'interface web (window.Android). */
    inner class Bridge {
        @JavascriptInterface
        fun getSchedule(): String {
            val s = BriefScheduler.load(this@MainActivity)
            return JSONObject().put("hour", s.hour).put("minute", s.minute).put("weekend", s.weekend).toString()
        }

        @JavascriptInterface
        fun setSchedule(hour: Int, minute: Int, weekend: Boolean) {
            BriefScheduler.save(this@MainActivity, BriefScheduler.Settings(hour, minute, weekend))
        }

        @JavascriptInterface
        fun appVersion(): String = BuildConfig.VERSION_NAME

        /** Barres système assorties au thème clair / sombre de l'interface. */
        @JavascriptInterface
        fun setBars(header: String, background: String, dark: Boolean) {
            val top = parseCssColor(header) ?: return
            val bottom = parseCssColor(background) ?: return
            runOnUiThread {
                window.statusBarColor = top
                window.navigationBarColor = bottom
                @Suppress("DEPRECATION")
                window.decorView.systemUiVisibility =
                    if (dark) 0 else android.view.View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
            }
        }
    }

    private fun parseCssColor(css: String): Int? = runCatching {
        val c = css.trim()
        if (c.startsWith("#")) return@runCatching android.graphics.Color.parseColor(c)
        val n = Regex("[0-9.]+").findAll(c).map { it.value.toFloat().toInt() }.toList()
        android.graphics.Color.rgb(n[0], n[1], n[2])
    }.getOrNull()

    companion object {
        private const val REQ_NOTIF = 1
        private const val REQ_GEO = 2
    }
}
