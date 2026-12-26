package com.istaryo.satellite

/**
 * What the dashboard's WebView loads and where it lets frames go (ADR 0553).
 * The page and its Artifact frames come from the page's own loopback origin;
 * a frame is sandboxed there by its policy, at an opaque origin. Outside the
 * origin only the pinned Mermaid that diagrams draw with loads
 * (imprint/artifacts/render.py's MERMAID_URL, which its integrity hash checks).
 */
object PageLoads {
    const val MERMAID = "https://cdn.jsdelivr.net/npm/mermaid@12.4.1/dist/mermaid.min.js"

    /** Whether the page may hand `url` to Android's share sheet: one web address, and nothing else. */
    fun shares(url: String) = url.length <= 8192 && Regex("https?://\\S+", RegexOption.IGNORE_CASE).matches(url)

    /** Whether the WebView fetches `url`; anything else gets an empty answer. */
    fun loads(url: String, origin: String) = url.startsWith(origin) || url == MERMAID

    /** Whether a navigation stops: every one of the page itself, and a frame's anywhere but an Artifact's files. */
    fun stops(url: String, origin: String, mainFrame: Boolean) = mainFrame || !url.startsWith(origin.trimEnd('/') + "/artifact/")

    /** Whether the page may hand `url` to Android's browser: a web address with a host, and no other scheme an app answers to. */
    fun leaves(url: String?) = url != null && url.length <= 8192 && WEB.matches(url)

    private val WEB = Regex("https?://[^/?#\\\\\\s]+[^\\s\\p{Cntrl}]*", RegexOption.IGNORE_CASE)
}
