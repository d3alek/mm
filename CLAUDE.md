# mm: rules for agents

## Visitor privacy comes first

People search this site about their own health. What a visitor types, searches or reads must never leave
the browser in a form tied to its words. This is the rule Alek cares most about on this project.

- Never send search or filter text anywhere: not to analytics, not as an event, not in a page path, URL,
  referrer or title. The search boxes keep their words in `?q=` of the visitor's own address bar only.
- Analytics (GoatCounter, `site/track.js`) sends page paths without the query string, external referrers
  without their query string, link-out hosts, menu clicks and the PDF download. Nothing else.
- Do not load third-party analytics scripts (for example GoatCounter's `count.js`): they send
  `location.search` and the full referrer, which carry search words. `site/track.js` builds the request itself.
- Before adding any tracking, logging, error reporting, third-party script, font, embed or CDN, check what
  it sends and ask Alek first. When unsure whether something is a privacy leak, treat it as one and ask.
