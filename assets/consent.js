/* Google Analytics with a consent choice.

   Analytics only loads on the real domain, so local previews never send data.
   Consent mode: visitors in the EU, UK and Switzerland start with analytics off until
   they choose; everyone else starts with it on and can turn it off. Advertising storage
   is always off. The choice is kept in localStorage and the banner does not return. */
(function () {
  if (location.hostname !== 'learningprofessionalscommunity.org') return;
  var ID = 'G-QSFNQ90HMZ', KEY = 'lpc-analytics';
  var STRICT = ['AT','BE','BG','HR','CY','CZ','DK','EE','FI','FR','DE','GR','HU','IE','IT','LV',
    'LT','LU','MT','NL','PL','PT','RO','SK','SI','ES','SE','IS','LI','NO','GB','CH'];

  window.dataLayer = window.dataLayer || [];
  function gtag() { dataLayer.push(arguments); }
  window.gtag = gtag;
  var deny = { analytics_storage: 'denied', ad_storage: 'denied', ad_user_data: 'denied', ad_personalization: 'denied' };
  gtag('consent', 'default', Object.assign({ region: STRICT }, deny));
  gtag('consent', 'default', { analytics_storage: 'granted', ad_storage: 'denied', ad_user_data: 'denied', ad_personalization: 'denied' });

  var saved = null;
  try { saved = localStorage.getItem(KEY); } catch (e) {}
  if (saved === 'granted') gtag('consent', 'update', { analytics_storage: 'granted' });
  if (saved === 'denied') gtag('consent', 'update', { analytics_storage: 'denied' });

  gtag('js', new Date());
  gtag('config', ID);
  var s = document.createElement('script');
  s.async = true;
  s.src = 'https://www.googletagmanager.com/gtag/js?id=' + ID;
  document.head.appendChild(s);

  if (saved) return;
  function choose(v) {
    try { localStorage.setItem(KEY, v); } catch (e) {}
    gtag('consent', 'update', { analytics_storage: v });
    bar.remove();
  }
  var bar = document.createElement('div');
  bar.className = 'consent';
  bar.setAttribute('role', 'region');
  bar.setAttribute('aria-label', 'Cookie choice');
  bar.innerHTML = '<p>We use Google Analytics to count visits and see which pages help. ' +
    '<a href="/privacy/">How we use it</a></p>' +
    '<div class="consent-actions"><button type="button" data-v="denied" class="btn btn-ghost">No thanks</button>' +
    '<button type="button" data-v="granted" class="btn btn-primary">OK</button></div>';
  bar.addEventListener('click', function (e) {
    var b = e.target.closest('button');
    if (b) choose(b.getAttribute('data-v'));
  });
  function show() { document.body.appendChild(bar); }
  if (document.body) show(); else document.addEventListener('DOMContentLoaded', show);
})();
