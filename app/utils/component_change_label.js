function(params) { return (params.value >= 0 ? '+' : '') + Number(params.value).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2}) + ' €'; }
