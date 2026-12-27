package com.istaryo.satellite

/** Cuts an answer into pieces to read one after the other, and says which language each is in. */
internal object Sentences {
    /** The longest piece, in characters: about ten seconds. The sound of a longer one would come late. */
    private const val LONGEST = 140
    /** The first piece is the one the person waits for. */
    private const val FIRST = 80
    /** Neighbours no longer than this together are read as one: each piece costs the same start. */
    private const val JOINED = 90

    private val LINE = Regex("[\\r\\n]+")
    private val AFTER_SENTENCE = Regex("(?<=[.!?…][\"'”’»)\\]]?)[ \\t\\u00a0]+")
    /** What ends in a full stop without ending the sentence: English as in Supertonic's own list, then Romanian, and the
     * number before an item of a list. */
    private val SHORTENED = Regex("(?:^|[\\s(\"„“])(?:mr|mrs|ms|dr|prof|sr|jr|ph\\.d|etc|e\\.g|i\\.e|vs|inc|ltd|co|corp|st|ave|blvd|" +
        "dl|dna|dnei|ing|nr|str|bd|pag|art|ex|cca|min|\\p{L})\\.$|^\\d{1,3}\\.$", RegexOption.IGNORE_CASE)
    private val CLAUSE = Regex("(?<=[,;:–—])[ \\t]+")

    /** Whole sentences where they fit, else cut after a comma, else after a word. */
    fun pieces(text: String, first: Boolean = false): List<String> {
        val pieces = mutableListOf<String>()
        for (line in text.split(LINE)) {
            var sentence = ""
            for (part in line.trim().split(AFTER_SENTENCE)) {
                sentence = if (sentence.isEmpty()) part else "$sentence $part"
                if (SHORTENED.containsMatchIn(sentence)) continue
                pieces += cut(sentence, first && pieces.isEmpty())
                sentence = ""
            }
            pieces += cut(sentence, first && pieces.isEmpty())
        }
        return pieces.filter { it.isNotBlank() }
    }

    private fun cut(sentence: String, first: Boolean): List<String> {
        val limit = if (first) FIRST else LONGEST
        if (sentence.length <= limit) return listOf(sentence)
        // A few words alone sound odd, so no cut comes before a third of the limit.
        val clause = CLAUSE.findAll(sentence).map { it.range }.lastOrNull { it.first in limit / 3..limit }
        val at = clause ?: sentence.lastIndexOf(' ', limit).takeIf { it > 0 && sentence.length > LONGEST }?.let { it..it } ?: return listOf(sentence)
        return listOf(sentence.substring(0, at.first)) + cut(sentence.substring(at.last + 1), false)
    }

    /** Whether [next] may be read together with [piece]. */
    fun joins(piece: String, next: String) = piece.length + next.length < JOINED

    // The commonest short words of each language. Romanian is often typed without its marks, so both spellings count.
    private val WORDS = mapOf(
        "en" to "the and is are was were am you your to of that this it its with for from have has had not what when where who how why will would can could should be been on at my we they he she his her there an or but do does did if about by up out no yes more one two some any here now next new i i'm it's don't you're",
        "ro" to "și si să sa că ca este e sunt nu cu la din pe un o ai am ați ati au are ale al lui ei mai pentru care ce când cand cum fost fi va vor voi în dar sau acum azi mâine maine după dupa până pana ora unde sunteți ești esti îți iti îmi imi nici doar foarte bună buna ziua da de spre sub peste între dacă daca acest această aceasta unu două doua trei nou nouă noua",
        "de" to "der die das und ist nicht ein eine zu mit auf für von sie ich du wir es im den dem auch wie heute morgen sind war haben hat",
        "fr" to "le les des est et une pour dans que qui vous nous je il elle pas sur avec sont cette aux du votre c'est de un la",
        "es" to "el los las y es una para por con que está están usted su como pero más hoy mañana del al hay tiene de un la",
        "it" to "il gli che è una per con non sono di della del questo questa come più oggi domani hai alle anche un la",
        "pt" to "os as é uma para com não você seu sua do em na mais hoje amanhã são está que de um",
        "nl" to "het een en van is niet dat met voor zijn op je ik wij ook maar vandaag morgen naar aan de",
        "hu" to "az és hogy nem egy van ez azt meg ma holnap vagy csak már",
        "pl" to "i w nie na się jest to że z do jak dzisiaj jutro są ale czy",
    ).mapValues { (_, words) -> words.split(' ').toSet() }
    private val WORD = Regex("[\\p{L}\\p{M}']+")
    private val ROMANIAN = Regex("[ăâîșțşţ]", RegexOption.IGNORE_CASE)
    private val ELSEWHERE = Regex("[äöüßéèêëçñõãåøæœłżźćńśěščřžůőű¿¡]", RegexOption.IGNORE_CASE)

    /** The language to read [piece] in: "en", "ro", or null for another one, which these voices do not read. A piece
     * that does not tell, such as a name or a time, is in the language of the one [before] it. */
    fun language(piece: String, before: String): String? {
        val letters = piece.filter(Char::isLetter)
        if (letters.count { Character.UnicodeScript.of(it.code) != Character.UnicodeScript.LATIN } * 2 > letters.length) return null
        val words = WORD.findAll(piece.lowercase().replace('’', '\'')).map { it.value }.toList()
        fun points(language: String) = words.count { it in WORDS.getValue(language) } + if (language == "ro") ROMANIAN.findAll(piece).count() else 0
        val best = WORDS.keys.maxBy { points(it) + if (it == before) .5 else 0.0 }
        // One word it shares with another language is no reason to change the voice, unless its letters agree.
        return if (best in COVERED) best else if (points(best) + ELSEWHERE.findAll(piece).count() >= 2) null else before
    }

    /** Romanian typed with the cedillas of older keyboards, with the commas its letters have: the voice misreads ţ. */
    fun commas(text: String) = text.replace('ş', 'ș').replace('ţ', 'ț').replace('Ş', 'Ș').replace('Ţ', 'Ț')

    private val COVERED = setOf("en", "ro")
}
