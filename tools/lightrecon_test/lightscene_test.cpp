#include "../../shared/bsp_source.h"
#include "../../shared/rd-rend2/lightscene.h"
#include "../../shared/rd-rend2/lightscene_local_math.h"
#include <fstream>
#include <thread>
#include <iostream>
#include <sstream>
#include <stdexcept>

using namespace LightScene;
using std::string;

static void check(bool condition)
{
	if (!condition) throw std::runtime_error("test assertion failed");
}

static string replace(string text, string from, string to)
{
	text.replace(text.find(from), from.size(), to);
	return text;
}

static void tests()
{
	auto closeTo = [](float x, float y) { check(std::abs(x-y) < 1e-5f); };
	closeTo(Cone(1.f,.5f,1.f,true), 1);
	closeTo(Cone(.5f,.5f,1.f,true), 0);
	closeTo(Cone(-1.f,.5f,1.f,true), 0);
	closeTo(Cone(.625f,.5f,1.f,true), .25f);
	closeTo(Cone(.875f,.5f,1.f,true), .75f);
	closeTo(Cone(.625f,.5f,1.f,false), .15625f);
	closeTo(Cone(.875f,.5f,1.f,false), .84375f);
	float uv[2];
	check(!CookieUV(-1,0,0,.8f,0,uv));
	check(CookieUV(1,0,0,.8f,0,uv));
	closeTo(uv[0],.5f); closeTo(uv[1],.5f);
	check(CookieUV(.8f,.3f,-.6f,.8f,0,uv));
	closeTo(uv[0],.25f); closeTo(uv[1],1);
	check(CookieUV(.8f,.3f,-.6f,.8f,1.57079633f,uv));
	closeTo(uv[0],1); closeTo(uv[1],.75f);
	// campaign_audit.photometry for flux 2, RGB (2,1,.5), white receiver.
	const float y = 2*.2126f+.7152f+.5f*.0722f;
	const float units = 33.333333f;
	const float cd = 1024*y/(.0001f*units*units);
	const float scale = PointNumerator(LocalScale(cd,true,.003f),units);
	for (float channel : {2.f,1.f,.5f})
		closeTo(channel/y * scale / (10000+64) / 3.14159265f,
			1024*channel / (10000+64) / 3.14159265f);
	closeTo(LocalScale(2000,true,.003f),.2f);
	closeTo(LocalScale(2000,false,.003f),6.f);
	World w;
	w.map = "a";
	w.bspSha256 = Hash("abc",3);
	check(w.bspSha256 == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
	w.entities = w.surfaces = 2;
	const string head = R"({"format":"openjk.lightscene","version":1,"map":"a","bspSha256":")" + w.bspSha256 +
		R"(","space":"JA_world","worldUnitsPerMeter":40,"colorSpace":"linearRec709","calibration":"previewEquivalent",
		"environment":{"period":"day","dome":{"profile":"sunny","diffuseHorizontalLux":10,"colorY1":[1,1,1]},"directional":null},"sources":[)";
	const string a = R"({"id":"lamp","origin":{"kind":"manual","surface":1},"colorY1":[1,1,1],"rangeWorld":16,
		"channels":{"direct":true,"indirect":false,"objects":true,"specular":true,"fog":false,"shadows":true},
		"emitter":{"kind":"point","center":[0,1,2],"radius":1,"peakCandela":10}})";
	const string b = replace(a, "lamp", "other");
	const string spot = replace(replace(a, "point", "spot"), R"("radius")",
		R"("direction":[1,0,0],"cosInner":1,"cosOuter":0.8,"falloff":"linearCosine","radius")");
	auto decode = [&](const string &json) { return Decode(w, 42, json.data(), json.size(), nullptr); };
	auto reject = [&](const string &json) {
		try { decode(json); } catch (const std::runtime_error &) { return; }
		throw std::runtime_error("accepted invalid input");
	};
	const string good = head+a+"]}";
	auto scaled = [&](string value) {
		return replace(good, R"("id")", R"("fogScale":)" + value + R"(,"id")");
	};
	check(decode(good)->sources[0].fogScale == 1.f);
	check(decode(scaled("0"))->sources[0].fogScale == 0.f);
	check(decode(scaled("0.99999999999999999"))->sources[0].fogScale == 1.f);
	check(decode(scaled("10e-1"))->sources[0].fogScale == 1.f);
	closeTo(decode(scaled("0.15"))->sources[0].fogScale, .15f);
	for (auto value : {"-1e-8","1.0000000000000001","1.2","1e999","1e-90","Infinity",
		"NaN","true","null","[]","{}","\"1\"",R"(1,"fog\u0053cale":0)"})
		reject(scaled(value));
	// Editor metadata must survive on disk without becoming a runtime field.
	string extended = replace(good, "{", R"({"editor":{"layers":[null,42]},)");
	extended = replace(extended, R"("period")", R"("skyNote":null,"period")");
	extended = replace(extended, R"("profile")", R"("extra":true,"profile")");
	extended = replace(extended, R"("id")", R"("bounceProxy":true,"id")");
	extended = replace(extended, R"("surface")", R"("review":"ok","surface")");
	extended = replace(extended, R"("fog")", R"("futureChannel":[1,2],"fog")");
	extended = replace(extended, R"("radius")", R"("customShapeData":{"radius":-1},"radius")");
	auto annotated = decode(extended);
	check(annotated->sources.size()==1 && annotated->sources[0].radius==1);
	check(annotated->sha256==Hash(extended.data(),extended.size()));
	reject(replace(extended, "radius\":1", "radius\":-1"));
	reject(replace(extended, R"("radius":1)", R"("right":[1,0,0],"radius":1)"));
	reject(replace(extended, R"("editor")", R"("editor":1,"editor")"));
	reject(replace(extended, R"("direct")", R"("typoDirect")"));
	check(decode(head+"]}")->diffuseHorizontalLux == 10);
	auto first = decode(head+a+","+b+"]}");
	auto second = decode(head+b+","+a+"]}");
	check(first->byId.at("lamp")==0 && second->byId.at("lamp")==1 && first->sha256 != second->sha256);
	check(decode(head+spot+"]}")->sources.front().falloff == Falloff::LinearCosine);
	check(decode(head+replace(spot,"linearCosine","smoothstep")+"]}")->sources.front().falloff == Falloff::Smoothstep);
	reject(head+a+","+a+"]}");
	reject(head+replace(a,"lamp",string(63,'x')+"a")+","+replace(a,"lamp",string(63,'x')+"b")+"]}");
	reject(replace(good,w.bspSha256,string(64,'a')));
	reject(replace(good,"\"version\":1","\"version\":2"));
	reject(replace(good,"\"id\"",R"("i\u0064":"two","id")"));
	reject(replace(good,"true","1"));
	reject(replace(good,"surface\":1","surface\":2"));
	reject(replace(good,"surface\":1","surfaces\":[1,1]"));
	reject(replace(good,"radius","other"));
	for (auto value : {"NaN","Infinity","1e39","1e-90","01","0","null"})
		reject(replace(good,"radius\":1",string("radius\":")+value));
	reject(good+string(1,0));
	reject(good.substr(0,good.size()-1));
	reject(head+replace(spot,"0.8","1")+"]}");
	const string cookie = R"("cookie":{"path":"img/test.png","mode":"mask","up":[0,1,0]},"radius")";
	reject(head+replace(a,"\"radius\"",cookie)+"]}");
	string withCookie = head+replace(spot,"\"radius\"",cookie)+"]}";
	reject(withCookie);
	auto provider = [](const string &) { return Hash("cookie",6); };
	check(Decode(w,43,withCookie.data(),withCookie.size(),provider)->cookieHashes.size()==1);
	{
		const auto plain = decode(head+spot+","+b+"]}");
		const auto authored = Decode(w,43,withCookie.data(),withCookie.size(),provider);
		const string row = R"({"path":"lighting/cookies/lens.png","mode":"mask","up":[0,1,0]})";
		const string maskHead = R"({"version":1,"map":"a","sceneSha256":")"+plain->sha256+R"(","bindings":{)";
		const string one = maskHead + R"("lamp":)" + row + "}}";
		const auto parse = [&](const string &s) { return DecodeSpotMasks(*plain,s.data(),s.size()); };
		const auto valid = parse(one);
		check(valid.bindings == 1 && valid.entries.size() == 1 && valid.rejected.empty());
		check(valid.entries[0].source == plain->byId.at("lamp") && valid.entries[0].up.y == 1);
		check(plain->cookieHashes.empty() && plain->sources[valid.entries[0].source].cookiePath.empty());
		const auto mixed = parse(maskHead + R"("lamp":)" + row + R"(,"other":)" + row +
			R"(,"bad":null,"lamp":)" + row + "}}");
		check(mixed.bindings == 4 && mixed.entries.size() == 1 && mixed.rejected.size() == 3);
		const auto hasCookie = replace(one,plain->sha256,authored->sha256);
		check(DecodeSpotMasks(*authored,hasCookie.data(),hasCookie.size()).entries.empty());
		for (const string &bad : {replace(one,"lighting/","../"),replace(one,"lens.png","sub/lens.png"),
			replace(one,"lens.png","lens.jpg"), replace(one,"lens.png","lens..png"),
			replace(one,"[0,1,0]","[1,0,0]"),replace(one,"[0,1,0]","[0,2,0]"),
			replace(one,"\"mask\"","\"rgb\""),replace(one,"\"up\"","\"unknown\"")})
			check(parse(bad).entries.empty());
		for (const string &bad : {replace(one,plain->sha256,"stale"),replace(one,"\"a\"","\"b\""),
			replace(one,"version\":1","version\":2"),replace(one,"bindings","bad"),string("{")})
		{
			try { parse(bad); } catch (const std::runtime_error &) { continue; }
			throw std::runtime_error("invalid mask library accepted");
		}
	}
	for (string bad : {replace(withCookie,"img/","../"),replace(withCookie,"[0,1,0]","[1,0,0]")})
	{
		try { Decode(w,44,bad.data(),bad.size(),provider); } catch (const std::runtime_error &) { continue; }
		throw std::runtime_error("invalid cookie");
	}
	check(CountEntities(R"({ "classname" "worldspawn" "message" "{" "}" "}" })") == 1);
	check(CountEntities("// {\n{} /* } */ { \"foo\" \"\" }") == 2);
	for (auto text : {"", "{", "{\"key\"}", "/*", "{} garbage"})
	{
		try { CountEntities(text); } catch (const std::runtime_error &) { continue; }
		throw std::runtime_error("invalid entity structure accepted");
	}
	check(BspSource::validLength(BspSource::MaxBytes, 144));
	check(!BspSource::validLength(BspSource::MaxBytes+1, 144));
	check(!BspSource::validLength(143, 144));
	check(!BspSource::validLength(-1, 144));
	int reads = 0;
	auto fakeRead = [&](char *data, int) {
		++reads;
		data[0] = 'x';
		return 144;
	};
	for (long size : {-1L, 0L, 143L, BspSource::MaxBytes + 1})
	{
		try { ReadChecked(size, 144, BspSource::MaxBytes, fakeRead); }
		catch (const std::runtime_error &) { continue; }
		throw std::runtime_error("invalid read size accepted");
	}
	check(reads == 0);
	auto complete = ReadChecked(144, 144, BspSource::MaxBytes, fakeRead);
	check(complete.size() == 144 && complete[0] == 'x' && reads == 1);
	bool shortRead = false;
	try { ReadChecked(145, 144, BspSource::MaxBytes, fakeRead); }
	catch (const std::runtime_error &) { shortRead = true; }
	check(shortRead && reads == 2);
	for (string exact : {"1", "1.0", "1e0", "1.00E+0", "10e-1", "0.01e2", "100.00e-2"})
	{
		check(decode(replace(good,"\"version\":1","\"version\":"+exact))->sources.size()==1);
		check(decode(replace(good,"surface\":1","surface\":"+exact))->sources[0].origin.surface==1);
	}
	for (string fractional : {"1.0000000000000001","0.99999999999999999","10000000000000001e-16",
		"9.99999999999999999E-1", "1e-999", "10.01e-1"})
	{
		reject(replace(good,"\"version\":1","\"version\":"+fractional));
		for (string key : {"surface","entity","fxEntity"})
			reject(replace(good,"surface\":1",key+"\":"+fractional));
		reject(replace(good,"surface\":1","surfaces\":["+fractional+"]"));
	}
	const string bsp1 = string(144, 'h') + "first";
	const string bsp2 = string(144, 'h') + "other";
	auto before = w.bspSha256;
	w.bspSha256 = BspHash(bsp1.data(), long(bsp1.size()));
	reject(replace(good,before,BspHash(bsp2.data(), long(bsp2.size()))));
	w.bspSha256 = before;
	bool unknownLength = false;
	try { BspHash(bsp1.data(), -1); } catch (const std::runtime_error &) { unknownLength = true; }
	check(unknownLength);

	const string tube = R"({"kind":"tube","start":[0,0,0],"end":[0.001,0,0],"radius":1,"luminanceNits":1})";
	const string segment = replace(good, R"({"kind":"point","center":[0,1,2],"radius":1,"peakCandela":10})", tube);
	reject(segment);
	check(decode(replace(segment,"0.001","0.00101"))->sources.size()==1);
	reject(replace(replace(segment,"[0,0,0]","[1000000,0,0]"),"0.001","1000000.01"));
	check(decode(replace(good,"\"version\":1","\"version\":1.0"))->sources.size()==1);
	check(decode(replace(good,"surface\":1","surface\":1e0"))->sources.size()==1);
	reject(replace(good,"surface\":1","surface\":1.1"));
	const string meta = replace(good, R"("surface":1)", R"("shader":"textures/my \u043b\u0430\u043c\u043f\u0430")");
	check(decode(meta)->sources.front().origin.shader == "textures/my \xd0\xbb\xd0\xb0\xd0\xbc\xd0\xbf\xd0\xb0");
	reject(replace(meta,"textures",string("\xc0\x80",2)));
	reject(replace(meta,"textures",R"(\ud800)"));
	reject(replace(meta,"textures",R"(\u0000)"));
	reject(replace(meta,"textures","../escape"));
	reject(replace(meta,"textures",string(255,'a')));
	reject(replace(good,"\"lamp\"",string(17,'[')+"0"+string(17,']')));
	reject(replace(good,"radius\":1","radius\":1e-999"));
	reject(replace(good,"radius\":1","radius\":"+string(65,'1')));
	reject(string("\xef\xbb\xbf")+good);
	const string longPath = "textures/" + string(242,'x') + ".png";
	check(longPath.size()==MaxVfsPath);
	auto longCookie = replace(withCookie,"img/test.png",longPath);
	check(Decode(w,1,longCookie.data(),longCookie.size(),provider)->cookieHashes.count(longPath)==1);
	auto tooLong = replace(longCookie,"textures/","textures/y");
	bool badPath = false;
	try { Decode(w,1,tooLong.data(),tooLong.size(),provider); } catch (const std::runtime_error &) { badPath = true; }
	check(badPath);
	World longWorld = w;
	longWorld.map = string(43,'a');
	string longMap = replace(good,"\"a\"","\""+longWorld.map+"\"");
	check(Decode(longWorld,1,longMap.data(),longMap.size(),nullptr)->world.map == longWorld.map);

	string padded = good;
	padded.resize(MaxBytes,' ');
	check(decode(padded)->sha256 == Hash(padded.data(), padded.size()));
	padded += ' ';
	reject(padded);
	string many = head;
	for (int i=0; i<MaxSources; ++i)
	{
		if (i) many += ',';
		many += replace(a,"lamp","light"+std::to_string(i));
	}
	check(decode(many+"]}")->byId.size()==MaxSources);
	reject(many+","+a+"]}");

	Publication pub;
	auto stage = [&](const string &data) {
		Attempt candidate;
		candidate.world = w;
		pub.prepare(candidate, data.data(), data.size(), nullptr);
		return candidate;
	};
	pub.commit(stage(good));
	auto pinned = pub.acquire();
	check(pinned && pinned->generation == 1 && pub.report().status == "ready");
	check(pub.queueReload());
	// Exercise the actual map transition, including pending command and
	// diagnostics, then unwind at the point an engine ERR_DROP can occur.
	pub.clear();
	try
	{
		auto candidate = stage(head+"]}");
		check(candidate.status == "empty" && candidate.view && !pub.acquire());
		check(pub.report().status.empty() && pub.report().world.map.empty());
		throw 1;
	}
	catch (int) {}
	check(!pub.acquire() && !pub.takeReload() && !pub.queueReload());
	check(pub.report().status.empty() && pub.report().reason.empty());
	pub.commit(stage(good));
	check(pub.acquire()->generation == 2 && pub.report().world.map == w.map);
	check(pub.queueReload() && pub.takeReload() && !pub.takeReload());
	auto recovered = pub.acquire();
	pub.commit(stage(withCookie));
	check(pub.acquire()==recovered && pub.report().status == "error" && !pub.report().reason.empty());
	std::atomic<unsigned> acquired(0), replaced(0);
	std::thread reader([&]() {
		for (unsigned i=1; i<=100; ++i)
		{
			auto view = pub.acquire();
			check(view && view->generation == i+1);
			acquired = i;
			while (replaced < i) std::this_thread::yield();
			check(view->sources.at(view->byId.at("lamp")).peakCandela == 10);
		}
	});
	for (unsigned i=1; i<=100; ++i)
	{
		while (acquired < i) std::this_thread::yield();
		auto previous = pub.acquire();
		pub.commit(stage("{"));
		check(pub.acquire() == previous);
		pub.clear();
		check(!pub.acquire());
		pub.commit(stage(good));
		check(pub.acquire()->generation == i+2);
		replaced = i;
	}
	reader.join();
	check(acquired == 100 && pinned->generation == 1);
	w.map = "b";
	check(decode(replace(good,"\"a\"","\"b\""))->byId.count("lamp") && first->world.map == "a");
}

int main(int argc, char **argv)
try
{
	if (argc==1) { tests(); return 0; }
	check(argc==6 || argc==7);
	World w;
	w.map = argv[1]; w.bspSha256 = argv[2];
	w.entities = std::stoi(argv[3]); w.surfaces = std::stoi(argv[4]);
	if (argc==7)
	{
		std::ifstream entities(argv[6],std::ios::binary);
		std::ostringstream lump;
		lump << entities.rdbuf();
		check(CountEntities(lump.str().c_str()) == w.entities);
	}
	std::ifstream input(argv[5],std::ios::binary);
	std::ostringstream bytes;
	bytes << input.rdbuf();
	string data = bytes.str();
	auto view = Decode(w,1,data.data(),data.size(),nullptr);
	std::cout << view->sha256 << " " << view->period << " " << view->diffuseHorizontalLux << " " << view->directNormalLux << "\n";
	for (const auto &s : view->sources)
		std::cout << s.id << " " << s.kind << " " << s.rangeWorld << " " << s.luminanceNits+s.peakCandela << "\n";
	return 0;
}
catch (const std::exception &e)
{
	std::cerr << e.what() << "\n";
	return 1;
}
