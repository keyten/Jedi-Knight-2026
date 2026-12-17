#include "../../shared/rd-rend2/lightscene.h"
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
	for (string bad : {replace(withCookie,"img/","../"),replace(withCookie,"[0,1,0]","[1,0,0]")})
	{
		try { Decode(w,44,bad.data(),bad.size(),provider); } catch (const std::runtime_error &) { continue; }
		throw std::runtime_error("invalid cookie");
	}
	Publication pub;
	auto pinned = pub.replace(w, good.data(), good.size(), nullptr);
	std::atomic<bool> stop(false);
	std::thread reader([&]() {
		while (!stop.load())
		{
			auto view = pub.acquire();
			if (view) check(view->sources.at(view->byId.at("lamp")).peakCandela == 10);
		}
	});
	for (unsigned i=0; i<100; ++i)
	{
		auto previous = pub.acquire();
		try { pub.replace(w, "{", 1, nullptr); } catch (const std::runtime_error &) {}
		check(pub.acquire() == previous);
		pub.clear();
		check(!pub.acquire());
		check(pub.replace(w, good.data(), good.size(), nullptr)->generation == i+2);
	}
	stop = true;
	reader.join();
	check(pinned->generation == 1);
	w.map = "b";
	check(decode(replace(good,"\"a\"","\"b\""))->byId.count("lamp") && first->world.map == "a");
}

int main(int argc, char **argv)
try
{
	if (argc==1) { tests(); return 0; }
	check(argc==6);
	World w;
	w.map = argv[1]; w.bspSha256 = argv[2];
	w.entities = std::stoi(argv[3]); w.surfaces = std::stoi(argv[4]);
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
