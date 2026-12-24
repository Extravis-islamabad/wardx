/** Runs inside the page (chrome.scripting), so it is one function that needs nothing outside it.
 *  Returns what it filled in: 'both', 'username', 'password' or null. */
export function fillForm(host, username, password) {
  // The page may have changed since the person clicked: only the site the account is for.
  if (location.hostname.toLowerCase() !== host) return null;

  const inputs = [];
  const collect = (root) => {
    for (const element of root.querySelectorAll('*')) {
      if (element instanceof HTMLInputElement) inputs.push(element);
      if (element.shadowRoot) collect(element.shadowRoot);
    }
  };
  collect(document);

  const usable = (input) => {
    const box = input.getBoundingClientRect();
    const style = getComputedStyle(input);
    return (
      !input.disabled && !input.readOnly && box.width > 1 && box.height > 1 &&
      style.visibility !== 'hidden' && Number(style.opacity) > 0.05
    );
  };
  const put = (input, value) => {
    input.focus();
    // Frameworks watch the element's own setter; the prototype's makes them notice the change.
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value);
    for (const type of ['input', 'change']) input.dispatchEvent(new Event(type, { bubbles: true, composed: true }));
  };
  const hint = (input) => `${input.autocomplete} ${input.name} ${input.id}`.toLowerCase();

  const shown = inputs.filter(usable);
  const secrets = shown.filter((i) => i.type === 'password' && i.autocomplete !== 'new-password');
  const secret = secrets.find((i) => i.autocomplete === 'current-password') ?? secrets[0];
  const names = shown.filter((i) => ['text', 'email', 'tel'].includes(i.type) && !/search|otp|one-time/.test(hint(i)));
  const telling = names.filter((i) => /user|email|login|account|kennung/.test(hint(i)));
  let name;
  if (secret) {
    const before = names.filter(
      (i) => i.form === secret.form && i.compareDocumentPosition(secret) & Node.DOCUMENT_POSITION_FOLLOWING,
    );
    name = before.filter((i) => telling.includes(i)).at(-1) ?? before.at(-1);
  } else {
    name = telling[0]; // the first of two pages: the password is asked for on the next one
  }
  if (name && username) put(name, username);
  if (secret) put(secret, password);
  if (secret) return name ? 'both' : 'password';
  return name ? 'username' : null;
}
