// Optional, host-compiled helper. Built-in assets only. No acquisition fallback.
// One bounded JSON array per input line. No paths, prompts, files or credentials.
import Foundation
import NaturalLanguage

func reply(_ data: Data) {
    FileHandle.standardOutput.write(data)
    FileHandle.standardOutput.write(Data([10]))
}

guard let embedding = NLEmbedding.sentenceEmbedding(for: .simplifiedChinese) else {
    reply(Data("null".utf8))
    exit(2)
}
while let line = readLine() {
    autoreleasepool {
        let input = Data(line.utf8)
        guard input.count <= 131072, let records = try? JSONDecoder().decode([String].self, from: input),
              (1...256).contains(records.count), records.allSatisfy({ (1...512).contains($0.utf8.count) })
        else { reply(Data("null".utf8)); return }
        var result = [[Double]]()
        for text in records {
            guard let vector = embedding.vector(for: text), vector.count == embedding.dimension,
                  vector.allSatisfy({$0.isFinite})
            else { reply(Data("null".utf8)); return }
            result.append(vector)
        }
        reply((try? JSONEncoder().encode(result)) ?? Data("null".utf8))
    }
}
