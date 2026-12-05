# Learning Professionals Community

The site at https://learningprofessionalscommunity.org, built with [Eleventy](https://www.11ty.dev/).

## How it is put together

- `src/_includes/base.njk` is the frame every page shares: page basics, the menu, the footer.
  Change the menu or footer there, once. The menu items live in `src/_data/nav.json`.
- Each page in `src/` holds only its own content and styles.
- `src/_data/members.json` holds the member count. A GitHub workflow refreshes it on Mondays.
- `assets/` is copied to the site as it is.
- The sitemap and the 404 page are generated.

## Working on it

    npm install
    npm run serve      # http://localhost:8765, rebuilds as you edit
    npm run build      # writes _site/

Pushing to `main` builds and publishes the site through `.github/workflows/deploy.yml`.
