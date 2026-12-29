// Run before styles and React so the first paint uses the user's preference.
(() => {
  let theme = 'dark'
  try {
    if (localStorage.getItem('pictal.theme') === 'light') theme = 'light'
  } catch { /* Persistent storage can be disabled. */ }
  document.documentElement.dataset.theme = theme
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'light' ? '#FBF8F7' : '#141618')
})()
