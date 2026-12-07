// Fill in Date of birth and Gender as soon as a full IC number is typed.
// Used on the online Register page and the staff Add/Edit patient form.
// A Malaysian IC is YYMMDD-PB-###G: the first 6 digits are the birthday and the
// last digit G is odd for male, even for female. Same rules as bday_from_ic() and
// gender_from_ic() in patients/services.py, which still check the values on submit.
(function () {
  var ic = document.getElementById("id_ic_no");
  var gender = document.getElementById("id_gender");
  var dob = document.getElementById("id_date_of_birth");
  if (!ic || !gender || !dob) return;

  function birthday(digits) {
    var yy = +digits.slice(0, 2), mm = +digits.slice(2, 4), dd = +digits.slice(4, 6);
    var nowYY = new Date().getFullYear() % 100;
    var year = (yy <= nowYY ? 2000 : 1900) + yy;   // e.g. in 2026: 07 -> 2007, 90 -> 1990
    var d = new Date(year, mm - 1, dd);
    if (d.getMonth() !== mm - 1 || d.getDate() !== dd) return null;  // e.g. 31 Feb
    return d;
  }

  function fill() {
    var digits = ic.value.replace(/\D/g, "");
    if (digits.length !== 12) return;

    gender.value = +digits[11] % 2 === 1 ? "M" : "F";
    gender.dispatchEvent(new Event("change", { bubbles: true }));

    var d = birthday(digits);  // null for an impossible date: box cleared, the server shows the IC error
    if (dob._flatpickr) {
      if (d) dob._flatpickr.setDate(d, true);   // dd/mm/yyyy box from datepicker.js
      else dob._flatpickr.clear();
    } else if (!d) {
      dob.value = "";
    } else {
      var pad = function (n) { return String(n).padStart(2, "0"); };
      dob.value = d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
    }
  }

  ic.addEventListener("input", fill);
})();
