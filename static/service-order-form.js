const buyerSelect = document.querySelector("#buyerSelect");
const siteAddress = document.querySelector("#siteAddress");
const fields = {
  contact: document.querySelector("#buyerContact"),
  contactDetails: document.querySelector("#buyerContactDetails"),
  email: document.querySelector("#buyerEmail"),
  owner: document.querySelector("#buyerOwner"),
  size: document.querySelector("#buyerSize"),
  country: document.querySelector("#buyerCountry"),
  manufacturer: document.querySelector("#buyerManufacturer")
};

function fillBuyerDetails(replaceAddress = false) {
  const option = buyerSelect.selectedOptions[0];
  fields.contact.value = option?.dataset.contact || "";
  fields.contactDetails.value = option?.dataset.contactDetails || "";
  fields.email.value = option?.dataset.email || "";
  fields.owner.value = option?.dataset.owner || "";
  fields.size.value = option?.dataset.size || "";
  fields.country.value = option?.dataset.country || "";
  if (replaceAddress || !fields.manufacturer.value) {
    fields.manufacturer.value = option?.dataset.manufacturerId || "";
  }
  if (replaceAddress || !siteAddress.value.trim()) {
    siteAddress.value = option?.dataset.address || "";
  }
}

buyerSelect.addEventListener("change", () => fillBuyerDetails(true));
fillBuyerDetails(false);

const buyerFilters = document.querySelector("#buyerFilters");
const buyerSearch = document.querySelector("#buyerSearch");
const buyerSort = document.querySelector("#buyerSort");
const [buyerPlaceholder, ...buyerOptions] = buyerSelect.options;
const buyerCollator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

function updateBuyerOptions() {
  const selectedValue = buyerSelect.value;
  const query = buyerSearch.value.trim().toLocaleLowerCase();
  const terms = query ? query.split(/\s+/) : [];
  const matching = buyerOptions.filter(option => {
    const searchText = `${option.textContent} ${option.dataset.address}`.toLocaleLowerCase();
    return option.value === selectedValue || terms.every(term => searchText.includes(term));
  });
  matching.sort((left, right) =>
    buyerCollator.compare(left.dataset[buyerSort.value], right.dataset[buyerSort.value]) ||
    buyerCollator.compare(left.dataset.number, right.dataset.number)
  );
  buyerPlaceholder.textContent = matching.length ? buyerPlaceholder.dataset.label : buyerPlaceholder.dataset.empty;
  buyerSelect.replaceChildren(buyerPlaceholder, ...matching);
  buyerSelect.value = selectedValue;
}

buyerSearch.addEventListener("input", updateBuyerOptions);
buyerSort.addEventListener("change", updateBuyerOptions);
buyerPlaceholder.dataset.label = buyerPlaceholder.textContent;
buyerFilters.hidden = false;
updateBuyerOptions();
