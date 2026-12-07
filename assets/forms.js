/* Shared form plumbing for learningprofessionalscommunity.org.
   Used by the call for proposals (proposals.njk) and the conference page's Keep me posted form.
   Forms post straight to HubSpot's public submissions endpoint: no HubSpot script, no iframe. */
(function () {
  /* Where submissions go.
     Fill in a form GUID and that form stops being a preview: its draft banner hides, its submit
     note changes, and it posts straight to HubSpot's public submissions endpoint. No HubSpot
     script, no iframe, our own markup throughout.
     Verified against this portal on 2026-11-22: the endpoint exists, takes no authentication,
     and did not reject a form that has reCAPTCHA enabled. It validates against the form
     definition, so every field name below must exist on the HubSpot form. */
  var PORTAL_ID = '4852423';

  function endpoint(guid) {
    return guid
      ? 'https://api.hsforms.com/submissions/v3/integration/submit/' + PORTAL_ID + '/' + guid
      : null;
  }

  function words(s) { return (String(s || '').trim().match(/\S+/g) || []).length; }

  function hutk() {
    return (document.cookie.match(/(?:^|;\s*)hubspotutk=([^;]*)/) || [])[1];
  }

  function payload(map) {
    var fields = [];
    Object.keys(map).forEach(function (k) {
      var v = map[k];
      if (v !== null && v !== undefined && String(v).trim() !== '') {
        /* Keys are contact properties unless prefixed with an object type, e.g. '0-2/name'
           is the company record's name (how the proposal form's Organization field is built). */
        var parts = k.indexOf('/') > -1 ? k.split('/') : ['0-1', k];
        fields.push({ objectTypeId: parts[0], name: parts[1], value: String(v).trim() });
      }
    });
    var context = { pageUri: location.href, pageName: document.title };
    var k = hutk();
    if (k) context.hutk = k;
    return { submittedAt: Date.now(), fields: fields, context: context };
  }

  /* Post to HubSpot, trying each payload variant in turn. HubSpot answers 400 when a field
     isn't on the form as built (FIELD_NOT_IN_FORM_DEFINITION) or a required one is missing,
     so later variants send the optional fields another way, or leave them out, rather than
     bouncing the person. Anything HubSpot says goes to the console for whoever debugs it. */
  function send(url, variants, i) {
    i = i || 0;
    return fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload(variants[i]))
    }).then(function (r) {
      if (r.ok) return r;
      return r.json().catch(function () { return {}; }).then(function (body) {
        if (window.console) console.warn('HubSpot rejected attempt ' + (i + 1) + ':', r.status, body);
        if (r.status === 400 && i + 1 < variants.length) return send(url, variants, i + 1);
        throw new Error(r.status);
      });
    });
  }

  function setErr(field, msg) {
    field.classList.toggle('invalid', !!msg);
    var e = field.querySelector('.err');
    if (msg) {
      if (!e) { e = document.createElement('p'); e.className = 'err'; field.appendChild(e); }
      e.textContent = msg;
    } else if (e) {
      e.remove();
    }
    return !msg;
  }

  function counters(form) {
    form.querySelectorAll('[data-max]').forEach(function (f) {
      var ta = f.querySelector('textarea');
      var max = +f.dataset.max;
      var out = f.querySelector('.count');
      function update() {
        var n = words(ta.value);
        out.textContent = n + ' / ' + max + ' words';
        out.classList.toggle('over', n > max);
      }
      ta.addEventListener('input', update);
      update();
    });
    form.addEventListener('input', function (e) {
      var f = e.target.closest('.field.invalid');
      if (f) setErr(f, '');
    });
  }

  function validate(form, extra) {
    var ok = true, first = null;
    function fail(field, msg) {
      if (!field) return;
      if (!setErr(field, msg)) { ok = false; first = first || field; }
    }
    form.querySelectorAll('[data-req]').forEach(function (f) {
      var el = f.querySelector('input, textarea');
      var v = el.value.trim();
      var msg = '';
      if (!v) msg = 'Please fill this in.';
      else if (f.hasAttribute('data-email') && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v)) msg = 'Enter an email address like name@example.org.';
      else if (f.dataset.max && words(v) > +f.dataset.max) msg = 'Please trim this to ' + f.dataset.max + ' words or fewer.';
      fail(f, msg);
    });
    if (extra) extra(fail);
    if (first) {
      var smooth = !matchMedia('(prefers-reduced-motion: reduce)').matches;
      first.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'center' });
      var el = first.querySelector('input, textarea');
      if (el) el.focus({ preventScroll: true });
    }
    return ok;
  }

  window.LPCForm = {
    endpoint: endpoint, words: words, send: send, setErr: setErr,
    counters: counters, validate: validate
  };

  /* The Keep me posted form, wherever it appears. */
  if (!document.getElementById('interest-form')) return;
  /* ---------------- Interest form ---------------- */
  var iForm = document.getElementById('interest-form');
  var iDone = document.getElementById('interest-done');
  var iNote = document.getElementById('draft-note-2');
  var iSubmitNote = document.getElementById('interest-note');
  var INTEREST_URL = endpoint('4f17bd3a-d57e-42b3-8a68-e34e2677468f'); // LPC Register Interest 2027
  var iLive = !!INTEREST_URL;

  if (iLive) {
    iNote.hidden = true;
    iSubmitNote.textContent = "We'll be in touch when there's something worth telling you.";
  }

  counters(iForm);

  /* Organization is optional here. The proposal form builds it on the company record
     ('0-2/name'), so try that first, then the contact's company field, then without it. */
  function interestVariants(d) {
    var base = {
      firstname: d.get('firstname'),
      lastname: d.get('lastname'),
      email: d.get('email'),
      lpc_event_interest: d.get('interest')
    };
    var org = String(d.get('org') || '').trim();
    if (!org) return [base];
    function withOrg(key) {
      var m = {};
      Object.keys(base).forEach(function (k) { m[k] = base[k]; });
      m[key] = org;
      return m;
    }
    return [withOrg('0-2/name'), withOrg('company'), base];
  }

  function iShowDone() {
    iForm.hidden = true;
    if (iNote) iNote.hidden = true;
    iDone.hidden = false;
    iDone.focus();
  }

  iForm.addEventListener('submit', function (e) {
    e.preventDefault();
    if (!validate(iForm)) return;
    var d = new FormData(iForm);
    if (!iLive) { iShowDone(); return; }
    var btn = iForm.querySelector('button[type=submit]');
    btn.disabled = true;
    btn.textContent = 'Sending...';
    send(INTEREST_URL, interestVariants(d))
      .then(function () {
        window.lpcTrack && window.lpcTrack('conference_interest', { interest: d.get('interest') || '' });
        iDone.querySelector('h2').textContent = "Thanks, You're on the List";
        iDone.querySelector('p').textContent = "You'll hear from us when there's a venue and tickets.";
        iShowDone();
      })
      .catch(function () {
        btn.disabled = false;
        btn.textContent = 'Register My Interest';
        iSubmitNote.textContent = "That didn't go through. Try again, or email james@jackrabbitlx.com and we'll add you.";
      });
  });

  document.getElementById('interest-again').addEventListener('click', function () {
    iDone.hidden = true;
    iForm.hidden = false;
    if (iNote && !iLive) iNote.hidden = false;
    iForm.querySelector('input').focus();
  });

})();
