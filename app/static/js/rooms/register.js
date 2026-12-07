const warningModalEl = document.getElementById("warning");
if (warningModalEl) {
  new bootstrap.Modal(warningModalEl, {
    backdrop: "static",
    keyboard: false,
  }).show();
}

const rentalForm = document.getElementById("rental_form");
if (rentalForm) {
  let submitted = false;
  rentalForm.addEventListener("submit", (event) => {
    if (submitted) {
      event.preventDefault();
      return;
    }
    submitted = true;
    setTimeout(() => {
      document
        .querySelectorAll('#rental_form [type="submit"], [form="rental_form"][type="submit"]')
        .forEach((btn) => {
          btn.disabled = true;
        });
    }, 0);
  });
}
