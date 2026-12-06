package com.sergio.cartera

import android.annotation.SuppressLint
import android.content.Context
import android.os.Bundle
import android.view.View
import android.webkit.JsResult
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebStorage
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout
import org.json.JSONObject

/**
 * CARTERA//TERMINAL en el móvil: una ventana que carga la página del servidor de la Pi.
 * Cuando se actualiza el servidor (git pull), la app ya muestra lo nuevo sin recompilarla.
 */
class MainActivity : AppCompatActivity() {

    private lateinit var web: WebView
    private lateinit var swipe: SwipeRefreshLayout
    private lateinit var panelAjustes: View
    private lateinit var panelError: View
    private lateinit var txtError: TextView
    private lateinit var editUrl: EditText
    private lateinit var editClave: EditText

    private val prefs by lazy { getSharedPreferences("cartera", Context.MODE_PRIVATE) }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        web = findViewById(R.id.web)
        swipe = findViewById(R.id.swipe)
        panelAjustes = findViewById(R.id.panelAjustes)
        panelError = findViewById(R.id.panelError)
        txtError = findViewById(R.id.txtError)
        editUrl = findViewById(R.id.editUrl)
        editClave = findViewById(R.id.editClave)
        val raiz: View = findViewById(R.id.raiz)
        val franja: View = findViewById(R.id.franja)
        val contenido: View = findViewById(R.id.contenido)

        // Márgenes del sistema (barra de estado, teclado, barra de navegación)
        ViewCompat.setOnApplyWindowInsetsListener(raiz) { _, insets ->
            val b = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.ime())
            franja.setPadding(0, b.top, 0, 0)
            contenido.setPadding(b.left, 0, b.right, b.bottom)
            insets
        }

        web.setBackgroundColor(0xFF000000.toInt())
        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true

        web.webViewClient = object : WebViewClient() {
            override fun onPageStarted(view: WebView?, url: String?, favicon: android.graphics.Bitmap?) {
                panelError.visibility = View.GONE
            }

            override fun onPageFinished(view: WebView?, url: String?) {
                // Si la página aún no tiene la clave guardada, se la pasamos una vez y recarga.
                val clave = JSONObject.quote(prefs.getString("clave", "") ?: "")
                val js = "(function(){try{if(!localStorage.getItem('cartok')){localStorage.setItem('cartok'," + clave + ");location.reload();}}catch(e){}})()"
                view?.evaluateJavascript(js, null)
            }

            override fun onReceivedError(view: WebView?, request: WebResourceRequest?, error: WebResourceError?) {
                if (request?.isForMainFrame == true) {
                    mostrarError("No puedo conectar con el servidor.\n(" + (error?.description ?: "error") + ")\n\nComprueba que la Pi está encendida y, fuera de casa, que Tailscale está activo.")
                }
            }
        }

        // Para que funcionen los avisos y confirmaciones de la página (¿Borrar?).
        web.webChromeClient = object : WebChromeClient() {
            override fun onJsAlert(view: WebView?, url: String?, message: String?, result: JsResult?): Boolean {
                AlertDialog.Builder(this@MainActivity)
                    .setMessage(message)
                    .setPositiveButton("OK") { _, _ -> result?.confirm() }
                    .setOnCancelListener { result?.cancel() }
                    .show()
                return true
            }

            override fun onJsConfirm(view: WebView?, url: String?, message: String?, result: JsResult?): Boolean {
                AlertDialog.Builder(this@MainActivity)
                    .setMessage(message)
                    .setPositiveButton("Sí") { _, _ -> result?.confirm() }
                    .setNegativeButton("No") { _, _ -> result?.cancel() }
                    .setOnCancelListener { result?.cancel() }
                    .show()
                return true
            }
        }

        // Deslizar hacia abajo = actualizar precios
        swipe.setColorSchemeColors(0xFF00FF41.toInt())
        swipe.setProgressBackgroundColorSchemeColor(0xFF001A06.toInt())
        swipe.setOnChildScrollUpCallback { _, _ -> web.scrollY > 0 }
        swipe.setOnRefreshListener {
            web.evaluateJavascript("if(typeof refrescarActual==='function'){refrescarActual()}", null)
            swipe.postDelayed({ swipe.isRefreshing = false }, 1000)
        }

        findViewById<TextView>(R.id.btnAjustes).setOnClickListener { abrirAjustes() }
        findViewById<Button>(R.id.btnCambiar).setOnClickListener { abrirAjustes() }
        findViewById<Button>(R.id.btnReintentar).setOnClickListener { cargar() }
        findViewById<Button>(R.id.btnCancelar).setOnClickListener {
            panelAjustes.visibility = View.GONE
            if (prefs.getString("url", "").isNullOrEmpty()) abrirAjustes()
        }
        findViewById<Button>(R.id.btnGuardar).setOnClickListener { guardar() }

        cargar()
    }

    override fun onResume() {
        super.onResume()
        // al volver a la app, precios al día
        web.evaluateJavascript("if(typeof refrescarActual==='function'){refrescarActual()}", null)
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        // atrás cierra primero la hoja abierta de la página
        web.evaluateJavascript("(function(){var v=document.getElementById('velo');if(v&&v.classList.contains('on')){cerrar();return 1}return 0})()") { r ->
            if (r != "1") {
                @Suppress("DEPRECATION")
                super.onBackPressed()
            }
        }
    }

    private fun cargar() {
        val url = prefs.getString("url", "") ?: ""
        if (url.isEmpty()) {
            abrirAjustes()
            return
        }
        panelAjustes.visibility = View.GONE
        panelError.visibility = View.GONE
        web.loadUrl(url)
    }

    private fun abrirAjustes() {
        editUrl.setText(prefs.getString("url", ""))
        editClave.setText(prefs.getString("clave", ""))
        panelError.visibility = View.GONE
        panelAjustes.visibility = View.VISIBLE
    }

    private fun guardar() {
        var url = editUrl.text.toString().trim().trimEnd('/')
        val clave = editClave.text.toString().trim()
        if (url.isEmpty()) {
            editUrl.error = "Escribe la dirección"
            return
        }
        if (!url.startsWith("http://") && !url.startsWith("https://")) url = "http://" + url
        prefs.edit().putString("url", url).putString("clave", clave).apply()
        // Borra lo guardado por la página (la clave anterior) para que se use la nueva
        WebStorage.getInstance().deleteAllData()
        panelAjustes.visibility = View.GONE
        cargar()
    }

    private fun mostrarError(texto: String) {
        txtError.text = texto
        panelError.visibility = View.VISIBLE
    }
}
