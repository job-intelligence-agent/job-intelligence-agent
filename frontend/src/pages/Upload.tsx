export default function Upload() {
  return (
    <div className="max-w-2xl mx-auto">
      <h1 className="text-2xl font-bold mb-6">Upload Resume</h1>
      <div className="border-2 border-dashed border-gray-700 rounded-xl p-12 text-center text-gray-500">
        <p>Drag and drop your PDF or DOCX resume here</p>
        <p className="mt-2 text-xs">PII is stripped before any AI processing</p>
      </div>
      {/* TODO: role targeting three-option prompt after parse */}
    </div>
  );
}
