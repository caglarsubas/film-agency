module.exports = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {extend: {
    fontFamily: {
      sans: ['Inter', 'Arial', 'sans-serif'],
      display: ['"Instrument Serif"', 'Georgia', 'serif']
    },
    colors: {
      ink: '#141618', paper: '#FBF8F7', silver: '#C6C9C7',
      carriage: '#183C35', brass: '#D5AD6A',
    }
  }}
}
