// Eleventy builds the site from src/ into _site/, which GitHub Pages publishes.
// Every page shares one frame (src/_includes/base.njk): head basics, menu, footer.
// Pages hold only their own content. Edit the menu or footer there, once.
export default function (eleventyConfig) {
  eleventyConfig.addPassthroughCopy({ "assets": "assets" });
  eleventyConfig.addPassthroughCopy({ "CNAME": "CNAME" });
  eleventyConfig.addPassthroughCopy({ "robots.txt": "robots.txt" });
  eleventyConfig.addPassthroughCopy({ ".nojekyll": ".nojekyll" });

  // A menu item is "current" on its own page and, for a dropdown, on any of its children.
  eleventyConfig.addFilter("isCurrent", (url, hrefs) =>
    [].concat(hrefs).some((h) => h === url));

  return {
    dir: { input: "src", output: "_site", includes: "_includes", data: "_data" },
    templateFormats: ["njk"],
    htmlTemplateEngine: "njk",
  };
}
