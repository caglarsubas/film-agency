import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'

type Language = 'en' | 'tr'
const storageKey = 'pictal.language'
const Locale = createContext<{language: Language; choose: (value: Language) => void} | null>(null)

export function LanguageProvider({children}: {children: ReactNode}) {
  const [language, choose] = useState<Language>(() => localStorage.getItem(storageKey) === 'tr' ? 'tr' : 'en')
  useEffect(() => {
    localStorage.setItem(storageKey, language)
    document.documentElement.lang = language
    document.title = language === 'en' ? 'Pictal · Studio' : 'Pictal · Stüdyo'
  }, [language])
  return <Locale.Provider value={{language, choose}}>{children}</Locale.Provider>
}

// Only translate exact seed values in their matching scope. User drafts,
// questions, identifiers, and any replacement text are never translated.
const examples: Record<string, Record<string, string>> = {
  D01: {'Kıyı Hattı': 'Coastal line'},
  D02: {'Kayıp Frekans': 'Lost frequency'},
  'D01/D01-S04': {
    'İskelede bekleyiş': 'Waiting at the pier',
    'Yolcu, iskeledeki sarı çizgiden ayrılmadan vapuru izler.':
      'The passenger watches the ferry without stepping away from the yellow line on the pier.',
    'İskelede bekleyiş için bakış yönü ve çıkış noktası eksik.':
      'Specify the eyeline and exit point for “Waiting at the pier”.',
  },
  'D01/D01-S06': {
    'Son vapur': 'The last ferry',
    'Vapur iskeleden uzaklaşırken yolcu biletini katlar.':
      'The passenger folds the ticket as the ferry pulls away from the pier.',
    'Son vapur için bakış yönü ve çıkış noktası eksik.':
      'Specify the eyeline and exit point for “The last ferry”.',
  },
  'D02/D02-S04': {
    'Yayın odası': 'The radio booth',
    'Sunucu mikrofonu kapatır. Kayıt ışığı bir an daha yanar.':
      'The host switches off the microphone. The recording light stays on for one more beat.',
    'Yayın odası için bakış yönü ve çıkış noktası eksik.':
      'Specify the eyeline and exit point for “The radio booth”.',
  },
}

const errors: Record<string, string> = {
  'İstek tamamlanamadı. Bilgileri kontrol edip yeniden deneyin.': 'Check the details and try again.',
  'Yerel uygulama yanıt vermiyor. Bağlantıyı kontrol edin.': 'The local app is not responding. Check the connection.',
  'Yalnız yerel uygulama kullanılabilir.': 'Use the local app for this request.',
  'Oturum, işlem veya alan bilgileri geçersiz.': 'Check the session, action and fields.',
  'Bu yapımda çalışma bulunamadı.': 'This production has no matching scene.',
  'Başvuru değişti. Güncel sürümü açın.': 'The submission has changed. Open the latest version.',
  'Geçersiz metin.': 'Enter valid text.',
  'İstek kimliği farklı bir işlemde kullanıldı.': 'A different action already used this request ID.',
  'Taslak başka bir işlemde değişti. Güncel sürümü inceleyin.': 'The draft changed elsewhere. Review the latest version.',
  'Bu başvuruda doğrulanmış çıktı bulunamadı.': 'This submission has no verified output.',
  'Rota kullanılamıyor veya istek kimliği farklı bir işleme ait.':
    'The route is unavailable or another action already used this request ID.',
}

export function useLanguage() {
  const locale = useContext(Locale)
  if (!locale) throw new Error('LanguageProvider is missing.')
  const english = locale.language === 'en'
  const t = (en: string, tr: string) => english ? en : tr
  return {
    ...locale, t,
    submission: (n: number) => t(`Submission ${n}`, `${n}. başvuru`),
    attemptLabel: (n: number) => t(`Attempt ${n}`, `${n}. deneme`),
    example: (project: string, text: string, work?: string) => {
      const entries = examples[work ? project + '/' + work : project]
      return english && entries && Object.hasOwn(entries, text) ? entries[text] : text
    },
    errorText: (text: string) => english ? errors[text] ?? 'The request failed. Please try again.' : text,
  }
}
