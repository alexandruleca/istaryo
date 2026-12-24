/** Northwind's pricing page: the Artifact the website's screenshot of a
 * Presentation shows. */
export const PRICING = `<!DOCTYPE html><html><head><meta charset="utf-8"><title>Pricing</title><meta name="viewport" content="width=device-width, initial-scale=1">
<style>
*{box-sizing:border-box} body{margin:0;font-family:Inter,system-ui,-apple-system,Segoe UI,sans-serif;color:#18181b;background:#fff}
nav{display:flex;justify-content:space-between;align-items:center;padding:18px 40px;border-bottom:1px solid #eee}
nav b{font-size:18px;letter-spacing:-.01em} nav a{color:#52525b;text-decoration:none;margin-left:22px;font-size:14px}
header{text-align:center;padding:56px 24px 8px} .eyebrow{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:#71717a;font-weight:600}
h1{font-size:42px;letter-spacing:-.025em;margin:12px 0 10px;line-height:1.1} header p{color:#52525b;font-size:17px;margin:0}
h2{text-align:center;font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:#71717a;margin:36px 0 0}
.plans{display:grid;grid-template-columns:repeat(3,1fr);gap:18px;max-width:900px;margin:20px auto;padding:0 24px}
.plan{border:1px solid #e4e4e7;border-radius:16px;padding:22px} .plan.hot{border:2px solid #18181b;box-shadow:0 20px 40px -24px rgba(0,0,0,.35)}
.plan h3{margin:0;font-size:15px} .price{font-size:34px;font-weight:700;margin:8px 0;letter-spacing:-.02em} .price small{font-size:13px;color:#71717a;font-weight:500}
.plan ul{padding:0;list-style:none;margin:14px 0;color:#52525b;font-size:14px;line-height:2}
.plan button{width:100%;padding:10px;border-radius:10px;border:1px solid #d4d4d8;background:#fff;font-weight:600;font-size:14px;font-family:inherit}
.plan.hot button{background:#18181b;color:#fff;border-color:#18181b}
.faq{max-width:640px;margin:8px auto 0;padding:0 24px;color:#52525b;font-size:15px;line-height:1.7;text-align:center}
</style></head><body>
<nav><b>Northwind</b><span><a href="docs/about.html">About us</a><a href="#">Docs</a><a href="#">Sign in</a></span></nav>
<header><div class="eyebrow">Pricing</div><h1>Simple plans for every team</h1><p>Start free. Upgrade when your team grows.</p></header>
<h2>Plans</h2>
<section class="plans">
<div class="plan"><h3>Starter</h3><div class="price">€0 <small>/ month</small></div><ul><li>3 projects</li><li>Community support</li><li>1 GB storage</li></ul><button>Start free</button></div>
<div class="plan hot"><h3>Team</h3><div class="price">€12 <small>/ seat</small></div><ul><li>Unlimited projects</li><li>Priority support</li><li>100 GB storage</li></ul><button>Start free trial</button></div>
<div class="plan"><h3>Business</h3><div class="price">€29 <small>/ seat</small></div><ul><li>SSO and audit log</li><li>A dedicated manager</li><li>1 TB storage</li></ul><button>Talk to sales</button></div>
</section>
<h2>Questions</h2><p class="faq">Can I change plans later? Yes, any time, and we prorate the difference.</p>
<div style="height:600px"></div>
</body></html>`;
