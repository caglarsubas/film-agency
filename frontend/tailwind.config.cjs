const token = name => `rgb(var(--${name}) / <alpha-value>)`

module.exports = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  darkMode: ['selector', '[data-theme="dark"]'],
  theme: {extend: {
    fontFamily: {
      sans: ['Inter', 'Arial', 'sans-serif'],
      display: ['"Instrument Serif"', 'Georgia', 'serif']
    },
    colors: {
      ink: token('ink'), paper: token('paper'), silver: token('silver'),
      panel: token('panel'), accent: token('accent'), field: token('field'),
      carriage: '#183C35', brass: '#D5AD6A', ivory: '#FBF8F7',
    },
    // The studio's green links use the contrasting cue in dark mode.
    textColor: {carriage: token('accent')},
  }}
}
