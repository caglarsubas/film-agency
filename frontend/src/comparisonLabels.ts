import { useLanguage } from './language'

export const names = {higgsfield: 'Higgsfield', brioi: 'Brioi', loopling: 'Loopling'}
export type Provider = keyof typeof names
export const providers = Object.keys(names) as Provider[]

export function useRouteLabels() {
  const {t} = useLanguage()
  const modes: Record<string, string> = {
    text_or_frames: t('Text or frames','Metin veya kare'), multi_reference: t('Multiple references','Çoklu referans'),
    unlimited: 'Unlimited', standard: t('Standard','Standart'),
  }
  const kinds: Record<string, string> = {
    text: t('Text','Metin'), frames: t('Frames','Kareler'), video: 'Video', images: t('Images','Görseller'),
  }
  return {
    mode: (key: string) => modes[key] ?? key,
    kind: (key: string) => kinds[key] ?? key,
  }
}
