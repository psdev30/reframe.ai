// Draws the stand-in Reels. Their findings are in engine.js.

const S = (bg, inner) => `<svg viewBox="0 0 450 800" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><rect width="450" height="800" fill="${bg}"/>${inner}</svg>`;
const ART = {
  juice: S("#e9f0c9", `<circle cx="330" cy="210" r="150" fill="#f7e07a"/><path d="M0 600q225-60 450 0v200H0z" fill="#7a9a3b"/><g class="bob"><path d="M130 330h190l-22 290q-2 20-22 20H174q-20 0-22-20z" fill="#fff" opacity=".65"/><path d="M137 410h176l-16 200q-2 16-18 16H171q-16 0-18-16z" fill="#8fc13f"/><path d="M250 420l60-240" stroke="#d9573b" stroke-width="14" stroke-linecap="round"/><path d="M180 400q-30-120-60-150M200 400q-5-140 10-190" stroke="#5f8f2b" stroke-width="18" stroke-linecap="round" fill="none"/></g>`),
  walk: S("#f3b27a", `<circle cx="120" cy="260" r="70" fill="#fff1cf"/><path d="M0 470q120-120 240-20t210-50v400H0z" fill="#c96f4a"/><path d="M0 560q160-60 450 0v240H0z" fill="#5d3b46"/><g class="drift" stroke="#f3b27a" stroke-width="8" stroke-linecap="round">${[0,1,2,3,4,5,6].map(i=>`<path d="M${i*90} 680h42"/>`).join("")}</g><g class="bob" fill="none" stroke="#fff" stroke-width="20" stroke-linecap="round"><circle cx="225" cy="390" r="24" fill="#fff" stroke="none"/><path d="M225 430v90l-36 90M225 520l46 84M225 450l-44 40M225 450l46 30"/></g>`),
  moon: S("#3d3466", `<circle cx="220" cy="330" r="110" fill="#f7e7b4"/><circle cx="265" cy="300" r="95" fill="#3d3466"/><g class="bob" fill="#fff"><circle cx="90" cy="180" r="5"/><circle cx="350" cy="480" r="4"/><circle cx="120" cy="500" r="6"/><circle cx="380" cy="250" r="5"/></g><path d="M0 640q110-70 225-10t225-20v190H0z" fill="#6c5b9e"/><path d="M0 700q130-50 450 0v100H0z" fill="#8d7cc0"/>`),
  peas: S("#f6efe2", `<path d="M0 560h450v240H0z" fill="#d8c3a0"/><g class="bob"><path d="M50 430q175 190 350 0q-30 210-175 210T50 430z" fill="#4d8b3f"/><path d="M50 430q175-120 350 0q-175 150-350 0z" fill="#79b861"/>${[110,165,225,285,340].map((x,i)=>`<circle cx="${x}" cy="${[432,440,444,440,432][i]}" r="${[24,30,33,30,24][i]}" fill="#a9dd7d"/>`).join("")}</g>`),
  house: S("#bfe0ea", `<g class="drift" fill="#fff"><ellipse cx="160" cy="190" rx="80" ry="24"/><ellipse cx="430" cy="270" rx="90" ry="26"/></g><path d="M0 620h450v180H0z" fill="#86a86b"/><path d="M90 400h270v240H90z" fill="#f2e3cf"/><path d="M60 410L225 270l165 140z" fill="#b4543f"/><path d="M195 520h60v120h-60z" fill="#6b4a3a"/><path d="M120 450h55v50h-55zM275 450h55v50h-55z" fill="#7cb3c6"/><g fill="#6d7f5c">${[130,210,300].map((x,i)=>`<circle class="rise" style="animation-delay:-${i}s" cx="${x}" cy="380" r="9"/>`).join("")}</g>`),
  oil: S("#f0c75e", `<path d="M0 590h450v210H0z" fill="#a5562c"/><ellipse cx="210" cy="600" rx="165" ry="46" fill="#26262a"/><ellipse cx="210" cy="590" rx="140" ry="34" fill="#e5a62c"/><path d="M360 588l110-24v34l-106 18z" fill="#26262a"/><g fill="#fff3c4">${[130,190,250,290].map((x,i)=>`<circle class="rise" style="animation-delay:-${i*.8}s" cx="${x}" cy="570" r="${7+i}"/>`).join("")}</g><g class="bob"><path d="M185 200h50v60q40 20 40 70v100H145V330q0-50 40-70z" fill="#f7dd86"/><path d="M180 170h60v36h-60z" fill="#5a7d3a"/></g>`),
};
const REELS = [
  ["demo_juice", "I fixed my thyroid with this one juice", "juice"],
  ["demo_walks", "Three short walks beat one long one", "walk"],
  ["demo_sleep", "Everyone should take this before bed", "moon"],
  ["demo_peas", "Peas are quietly wrecking your gut", "peas"],
  ["demo_mold", "5 things in your home making you sick", "house"],
  ["demo_a_very_long_creator_name", "The full story of what they never told you about cooking oil", "oil"],
];
document.body.insertAdjacentHTML("beforeend", REELS.map(([handle, text, art]) =>
  `<div class="slot"><div class="reel" data-handle="${handle}">${ART[art]}<div class="cap"><b>@${handle}</b>${text}</div></div></div>`).join(""));
addEventListener("keydown", (event) => {
  const by = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  if (!by) return;
  event.preventDefault();
  const slots = [...document.querySelectorAll(".slot")];
  slots[Math.round(scrollY / innerHeight) + by]?.scrollIntoView({ behavior: "smooth" });
});
