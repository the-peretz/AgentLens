export function mappingOptions(names, selected) {
  const options = names.map((name) => ({ value: name, label: name }));
  if (selected && !names.includes(selected)) {
    options.unshift({ value: selected, label: `${selected} (not verified)` });
  }
  return options;
}
