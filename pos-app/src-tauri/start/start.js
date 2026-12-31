const { invoke } = window.__TAURI_INTERNALS__;
const $ = (id) => document.getElementById(id);

const MESSAGES = {
  invalid: ["هذا العنوان غير صحيح.", "This address is not valid."],
  not_https: ["يجب أن يبدأ العنوان بـ https.", "The address must start with https."],
  no_answer: ["لا يوجد رد من نقطة البيع. تحقق من الإنترنت والعنوان ثم حاول مرة أخرى.", "The till did not answer. Check the internet and the address, then try again."],
  not_saved: ["تعذر حفظ العنوان على هذا الجهاز.", "The address could not be saved on this computer."],
  not_opened: ["تعذر فتح نقطة البيع. حاول مرة أخرى.", "The till could not be opened. Try again."],
};

function show(code) {
  const [ar, en] = code ? MESSAGES[code] || MESSAGES.not_opened : [];
  $("message").replaceChildren();
  if (!ar) return;
  const english = Object.assign(document.createElement("span"), { lang: "en", dir: "ltr", textContent: en });
  $("message").append(ar, english);
}

async function open(text) {
  const address = await invoke("check_address", { text });
  // Only asks whether anything answers there; the answer itself can't be read from here.
  await fetch(address, { mode: "no-cors", cache: "no-store", credentials: "omit", signal: AbortSignal.timeout(15000) }).catch(() => {
    throw "no_answer";
  });
  await invoke("open_till", { text: address });
}

$("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  show();
  $("open").disabled = true;
  try {
    await open($("address").value);
  } catch (code) {
    show(code);
    $("address").focus();
  } finally {
    $("open").disabled = false;
  }
});

// Changing it: offer the way back.
invoke("current_address").then((address) => {
  if (!address) return;
  $("address").value = address;
  $("warning").hidden = $("cancel").hidden = false;
  $("cancel").addEventListener("click", () => invoke("open_till", { text: address }).catch(show));
});
