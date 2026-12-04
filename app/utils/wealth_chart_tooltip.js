function(params) { return params[0].axisValueLabel + '<br/>' + params.map(function(item) { return item.marker + item.seriesName + ': ' + Number(item.value).toFixed(2) + ' €'; }).join('<br/>'); }
