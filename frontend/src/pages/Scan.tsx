export default function Scan() {
  return (
    <div className="max-w-3xl mx-auto">
      <h1 className="text-2xl font-bold mb-6">Configure Scan</h1>
      <div className="grid grid-cols-3 gap-4">
        {[{ tier: 20, label: "Quick", time: "~5 min" }, { tier: 50, label: "Standard", time: "~15 min" }, { tier: 100, label: "Deep", time: "~30 min" }].map(t => (
          <div key={t.tier} className="border border-gray-700 rounded-xl p-6 cursor-pointer hover:border-blue-500">
            <h2 className="text-lg font-semibold">{t.label}</h2>
            <p className="text-gray-400 text-sm mt-1">{t.tier} jobs · {t.time}</p>
          </div>
        ))}
      </div>
      {/* TODO: cost estimate, source selection, confirm button, live log stream */}
    </div>
  );
}
