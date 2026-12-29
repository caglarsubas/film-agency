module.exports = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {extend: {
    fontFamily: {
      sans: ['Geist', 'system-ui', 'sans-serif'],
      mono: ['Geist Mono', 'ui-monospace', 'monospace']
    },
    colors: {
      ink: '#172826', muted: '#586965', line: '#dce3e0', paper: '#f4f7f5',
      sea: '#126559', wash: '#e1f1ec'
    }
  }}
}
