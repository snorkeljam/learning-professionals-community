// A fresh value on every build, added to asset URLs so browsers fetch new CSS and JS
// after each deploy instead of reusing a cached copy for up to ten minutes.
export default { v: Date.now().toString(36) };
